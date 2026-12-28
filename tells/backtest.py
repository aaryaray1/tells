import argparse

import numpy as np
import pandas as pd

from tells.habits import PRIOR_ROUNDS, expected_rate
from tells.results import save
from tells.scout import MAX_FINDINGS, MIN_EXPECTED, MIN_MAP_ROUNDS, MIN_PEER_ROUNDS, MOST_HABITS, ranking
from tells.store import LEAGUE, connect

SETUP = "player, team, league, agent, map, side, ability"
PEERS = "league, agent, map, side, ability"
LATER = 8
SHARE = 0.7
WEIGHTS = (4, 8, 12, 20, 35, 60, 100, 200, 400)

# Dates are map starts, so six hours leave room for a long or delayed last map
SPANS = "select series, min(began) as series_began, max(began) + interval 6 hour as series_ended from round_info group by series"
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
        from casts where kind = $kind and x is not null and y is not null""",
    "operator": """
        select distinct series, session, game, round, player, 'operator' as ability,
               floor(x / $cell)::int as cx, floor(y / $cell)::int as cy
        from positions where t between 5 and 20 and $kind = 'operator'""",
}
QUERY = """
with chances as ({chances}),
events as ({events}),
spans as ({spans}),
split as (select chances.*, series_began >= $cut as later from chances join spans using (series)
          where (series_ended < $cut or series_began >= $cut) and ($until is null or series_ended < $until)),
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


def cutoffs(con, share=SHARE):
    """Gives each league its own test date, since their seasons end months apart."""
    query = f"select {LEAGUE} as league, quantile_disc(began, $s) from round_info group by league order by league"
    return dict(con.execute(query, {"s": share}).fetchall())


def open_maps(con, cut):
    """Lists the maps a coach could have picked before a date."""
    query = f"with spans as ({SPANS}) select map from round_info join spans using (series) where series_ended < $cut group by map having count(*) >= $least"
    return {name for (name,) in con.execute(query, {"cut": cut, "least": MIN_MAP_ROUNDS}).fetchall()}


def dates(cuts):
    return {league: str(cut.date()) for league, cut in cuts.items()}


def tuning_date(con, league, cut, share=SHARE):
    """Splits a league's past once more, so choices can be made without the matches kept for the test."""
    query = f"select quantile_disc(began, $s) from round_info where {LEAGUE} = $league and began < $cut"
    return con.execute(query, {"s": share, "league": league, "cut": cut}).fetchall()[0][0]


def habits(con, kind, cut, cell=1000, earlier=10, later=LATER, until=None):
    group = "operator" if kind == "operator" else "utility"
    query = QUERY.format(chances=CHANCES[group], events=EVENTS[group], spans=SPANS, setup=SETUP, peers=PEERS)
    return con.execute(query, {"kind": kind, "cut": cut, "cell": cell, "earlier": earlier, "later": later, "until": until}).df()


def best_weight(frame):
    """Picks how many rounds other players' rate should count for, from matches before the test date."""
    frame = forecast_on_screen(frame, limit=len(frame) or 1)
    frame = frame[frame.n1 >= LATER]
    if frame.empty:
        return PRIOR_ROUNDS
    later = frame.k1 / frame.n1
    loss = {w: float((((frame.k0 + w * frame.others) / (frame.n0 + w) - later) ** 2 * frame.n1).sum()) for w in WEIGHTS}
    return float(min(WEIGHTS, key=lambda w: (round(loss[w], 9), w)))


def ranked(frame, weight, least_peers=MIN_PEER_ROUNDS):
    """Orders habits that stand out from others the way the screens do."""
    expected = (frame.k0 + weight * frame.others) / (frame.n0 + weight)
    kept = frame.assign(expected=expected, edge=expected - frame.others)
    kept = kept[(kept.k0 > 0) & (kept.peers >= least_peers) & (kept.edge > 0)]
    order = [ranking(*row) for row in kept[["edge", "n0", *IDENTITY]].itertuples(index=False)]
    return kept.iloc[sorted(range(len(kept)), key=order.__getitem__)]


def forecast_on_screen(frame, weight=PRIOR_ROUNDS, least_peers=MIN_PEER_ROUNDS, limit=MAX_FINDINGS):
    """Keeps the habits the Utility screen would have listed for one side from the earlier matches."""
    return ranked(frame, weight, least_peers).groupby(["team", "map", "side"]).head(limit)


def forecast_in_brief(frame):
    """Keeps the habits the Brief would have printed for one side from the earlier matches."""
    kept = ranked(frame, frame.weight)
    kept = kept[kept.expected >= MIN_EXPECTED].drop_duplicates(["team", "map", "side", "player", "ability"])
    return kept.groupby(["team", "map", "side"]).head(MOST_HABITS)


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
    gain, low, high = improvement(loss, "raw", picks)
    over, least, most = improvement(loss, "league", picks)
    return {"habits": len(frame), "players": len(loss), "raw": mean["raw"], "league": mean["league"],
            "blend": mean["blend"], "gain": gain, "low": low, "high": high,
            "leagueGain": over, "leagueLow": least, "leagueHigh": most}


def improvement(loss, rival, picks):
    """Gives the share of a rival's squared error the forecast removes, with a range that counts every draw. An exact rival has no share."""
    saved, rounds = (loss[rival] - loss["blend"]).to_numpy(), loss["rounds"].to_numpy()
    exact = loss[rival].sum() <= 0
    size = (loss["blend"] if exact else loss[rival]).sum() / rounds.sum()
    drawn = saved[picks].sum(axis=1) / rounds[picks].sum(axis=1) / (size or 1)
    return (np.nan if exact else saved.sum() / loss[rival].sum(), *np.percentile(drawn, [2.5, 97.5]))


def scored(group, weight, later=LATER):
    """Scores one set of forecasts on the later matches, or returns nothing when it can't be compared."""
    group = group[group.n1 >= later]
    found = errors(group, weight, floor=0)
    if not found:
        return None
    setups = group.drop_duplicates(["player", "team", "agent", "map", "side", "ability"])
    held = {series for one in setups.held for series in one}
    rounds = setups.drop_duplicates(["player", "team", "agent", "map", "side"]).n1.sum()
    return {k: float(v) if np.isfinite(v) else None for k, v in found.items()} | {
        "weight": weight, "habits": found["habits"], "players": found["players"], "rounds": int(rounds), "series": len(held)}


def by_league(frame, weight=PRIOR_ROUNDS, later=LATER):
    """Scores the forecasts the screen would show, one result per league."""
    found = {league: scored(group, weight, later) for league, group in forecast_on_screen(frame, weight).groupby("league")}
    return {league: test for league, test in found.items() if test}


def brief_numbers(found):
    """Shortens a result for printing. A share is missing when the rival was exactly right."""
    return {k: v if v is None else round(float(v), 4) for k, v in (found or {}).items()}


def main():
    parser = argparse.ArgumentParser(description="Do habits from earlier matches hold in later ones?")
    parser.add_argument("--cell", type=int, default=1000)
    parser.add_argument("--share", type=float, default=SHARE, help="share of rounds before the cutoff")
    args = parser.parse_args()
    with connect() as con:
        cuts = cutoffs(con, args.share)
        screen, weights, printed = ({kind: {} for kind in KINDS} for _ in range(3))
        for league, cut in cuts.items():
            print(f"\n{league}, tested on matches from {cut.date()}")
            seen, maps = [], open_maps(con, cut)
            for kind in (*KINDS, "operator"):
                every = habits(con, kind, cut, args.cell)
                frame = every[every.league == league]
                print(f"\n{kind}")
                print(bands(frame).round(3).to_string(index=False))
                print("all strong habits", brief_numbers(errors(frame)))
                if kind in KINDS:
                    past = habits(con, kind, tuning_date(con, league, cut, args.share), args.cell, until=cut)
                    weights[kind][league] = best_weight(past[past.league == league])
                    shown = habits(con, kind, cut, args.cell, later=0)
                    shown = shown[(shown.league == league) & shown["map"].isin(maps)]
                    screen[kind] |= by_league(shown, weights[kind][league])
                    seen.append(shown.assign(kind=kind, weight=weights[kind][league]))
                    print("forecast on screen", brief_numbers(screen[kind].get(league)))
            chosen = forecast_in_brief(pd.concat(seen, ignore_index=True))
            for kind in KINDS:
                found = scored(chosen[chosen.kind == kind], weights[kind][league])
                if found:
                    printed[kind][league] = found
                print("forecast in the brief", kind, brief_numbers(found))
        if args.cell == 1000 and args.share == SHARE:
            save(con, "habits", {"cutoffs": dates(cuts), "weights": weights, "kinds": screen, "brief": printed})


if __name__ == "__main__":
    main()
