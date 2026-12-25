import argparse

import numpy as np
import pandas as pd

from tells.habits import PRIOR_ROUNDS, expected_rate
from tells.results import save
from tells.scout import MAX_FINDINGS, MIN_PEER_ROUNDS, ranking
from tells.store import LEAGUE, connect

SETUP = "player, team, league, agent, map, side, ability"
PEERS = "league, agent, map, side, ability"
LATER = 8
IDENTITY = ["player", "agent", "ability", "cx", "cy", "side", "league"]
BANDS = ((0.3, 0.5), (0.5, 0.7), (0.7, 1.01))
KINDS = ("placeable", "recon", "smoke", "stall", "flash")

CHANCES = {
    "utility": f"""
        select p.series, p.session, p.game, p.round, p.player, p.team, {LEAGUE} as league, p.agent, p.map, p.side, a.ability
        from player_rounds p
        join (select distinct agent, ability from player_rounds join casts using (series, session, game, round, player)
              where kind = $kind) a using (agent)""",
    "operator": f"""
        select series, session, game, round, player, team, {LEAGUE} as league, 'any' as agent, map, side,
               'operator' as ability
        from player_rounds where weapon = 'Operator' and $kind = 'operator'""",
}
EVENTS = {
    "utility": """
        select distinct series, session, game, round, player, ability,
               floor(x / $cell)::int as cx, floor(y / $cell)::int as cy
        from casts where kind = $kind and x is not null""",
    "operator": """
        select distinct series, session, game, round, player, 'operator' as ability,
               floor(x / $cell)::int as cx, floor(y / $cell)::int as cy
        from positions where t between 5 and 20 and $kind = 'operator'""",
}
QUERY = """
with chances as ({chances}),
events as ({events}),
spans as (select series, min(began) as series_began, max(began) as series_ended from round_info group by series),
split as (select chances.*, series_began >= $cut as later from chances join spans using (series)
          where series_ended < $cut or series_began >= $cut),
rounds as (select {setup}, count(*) filter (not later) as n0, count(*) filter (later) as n1,
                  list(distinct series order by series) filter (later) as held
           from split group by all),
hits as (select {setup}, cx, cy, count(*) filter (not later) as k0, count(*) filter (later) as k1
         from split join events using (series, session, game, round, player, ability) group by all),
team_rounds as (select team, {peers}, sum(n0) as n from rounds group by all),
team_hits as (select team, {peers}, cx, cy, sum(k0) as k from hits group by all),
league_rounds as (select {peers}, sum(n) as n from team_rounds group by all),
league_hits as (select {peers}, cx, cy, sum(k) as k from team_hits group by all)
select {setup}, cx, cy, coalesce(h.k0, 0) as k0, coalesce(h.k1, 0) as k1, r.n0, r.n1, r.held,
       lr.n - tr.n as peers, (lh.k - coalesce(th.k, 0)) / nullif(lr.n - tr.n, 0) as others
from rounds r
join league_hits lh using ({peers})
join league_rounds lr using ({peers})
join team_rounds tr using (team, {peers})
left join team_hits th using (team, {peers}, cx, cy)
left join hits h using ({setup}, cx, cy)
where r.n0 >= $earlier and r.n1 >= $later and lh.k > 0
"""


def cutoff(con, share=0.7):
    return con.execute("select quantile_disc(began, $s) from round_info", {"s": share}).fetchall()[0][0]


def habits(con, kind, cut, cell=1000, earlier=10, later=LATER):
    group = "operator" if kind == "operator" else "utility"
    query = QUERY.format(chances=CHANCES[group], events=EVENTS[group], setup=SETUP, peers=PEERS)
    return con.execute(query, {"kind": kind, "cut": cut, "cell": cell, "earlier": earlier, "later": later}).df()


def forecast_on_screen(frame, least_peers=MIN_PEER_ROUNDS, limit=MAX_FINDINGS):
    """Keeps the habits the Utility screen would have listed for one side from the earlier matches."""
    edge = (frame.k0 + PRIOR_ROUNDS * frame.others) / (frame.n0 + PRIOR_ROUNDS) - frame.others
    kept = frame.assign(edge=edge)[(frame.k0 > 0) & (frame.peers >= least_peers) & (edge > 0)]
    order = [ranking(*row) for row in kept[["edge", "n0", *IDENTITY]].itertuples(index=False)]
    kept = kept.iloc[sorted(range(len(kept)), key=order.__getitem__)]
    return kept.groupby(["team", "map", "side"]).head(limit)


def bands(frame):
    past, future = frame.k0 / frame.n0, frame.k1 / frame.n1
    rows = []
    for low, high in BANDS:
        chosen = (past >= low) & (past < high)
        if chosen.any():
            rows.append({"seen": f"{low:.0%}-{min(high, 1):.0%}", "habits": int(chosen.sum()),
                         "earlier": past[chosen].mean(), "later": future[chosen].mean(),
                         "others": frame.others[chosen].mean(), "vanished": (future[chosen] < 0.1).mean()})
    return pd.DataFrame(rows)


def errors(frame, weight=PRIOR_ROUNDS, draws=500, seed=0, floor=0.3):
    """Compares three forecasts of the later rate, resampling players for the interval."""
    frame = frame[frame.others.notna() & ((frame.k0 / frame.n0 >= floor) | (frame.others >= floor))]
    if frame.empty:
        return None
    future = frame.k1 / frame.n1
    blend = [expected_rate(int(k), int(n), min(1.0, o), weight)
             for k, n, o in zip(frame.k0, frame.n0, frame.others, strict=True)]
    loss = pd.DataFrame({
        "raw": (frame.k0 / frame.n0 - future) ** 2 * frame.n1,
        "league": (frame.others - future) ** 2 * frame.n1,
        "blend": (np.array(blend) - future) ** 2 * frame.n1,
        "rounds": frame.n1,
    }).groupby(frame.player).sum()
    mean = loss.sum() / loss["rounds"].sum()
    picks = np.random.default_rng(seed).integers(0, len(loss), (draws, len(loss)))
    raw, mixed = loss["raw"].to_numpy(), loss["blend"].to_numpy()
    gains = [1 - mixed[p].sum() / raw[p].sum() for p in picks if raw[p].sum() > 0]
    low, high = np.percentile(gains, [2.5, 97.5]) if gains else (np.nan, np.nan)
    gain = 1 - mean["blend"] / mean["raw"] if mean["raw"] > 0 else np.nan
    return {"habits": len(frame), "players": len(loss), "raw": mean["raw"], "league": mean["league"],
            "blend": mean["blend"], "gain": gain, "low": low, "high": high}


def by_league(frame, later=LATER):
    """Scores the forecasts the screen would show, one result per league."""
    out, shown = {}, forecast_on_screen(frame)
    for league, group in shown[shown.n1 >= later].groupby("league"):
        found = errors(group, floor=0)
        if found and np.isfinite(found["gain"]):
            setups = group.drop_duplicates(["player", "team", "agent", "map", "side"])
            held = {series for one in setups.held for series in one}
            out[league] = {k: float(v) for k, v in found.items()} | {
                "habits": found["habits"], "players": found["players"], "rounds": int(setups.n1.sum()), "series": len(held)}
    return out


def main():
    parser = argparse.ArgumentParser(description="Do habits from earlier matches hold in later ones?")
    parser.add_argument("--cell", type=int, default=1000)
    parser.add_argument("--share", type=float, default=0.7, help="share of rounds before the cutoff")
    args = parser.parse_args()
    with connect() as con:
        cut, screen = cutoff(con, args.share), {}
        print("cutoff", cut)
        for kind in (*KINDS, "operator"):
            frame = habits(con, kind, cut, args.cell)
            print(f"\n{kind}")
            print(bands(frame).round(3).to_string(index=False))
            print("all strong habits", {k: round(float(v), 4) for k, v in (errors(frame) or {}).items()})
            if kind in KINDS:
                screen[kind] = by_league(habits(con, kind, cut, args.cell, later=0))
                for league, found in screen[kind].items():
                    print("forecast on screen,", league, {k: round(v, 4) for k, v in found.items()})
        if args.cell == 1000 and args.share == 0.7:
            save(con, "habits", {"cutoff": str(cut.date()), "kinds": screen})


if __name__ == "__main__":
    main()
