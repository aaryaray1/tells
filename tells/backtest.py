import argparse

import numpy as np
import pandas as pd

from tells.habits import expected_rate
from tells.store import connect

SETUP = "player, agent, map, side, ability"
LEAGUE = "case when event like 'Game Changers%' then 'Game Changers' else 'VCT' end"
BANDS = ((0.3, 0.5), (0.5, 0.7), (0.7, 1.01))

CHANCES = {
    "utility": """
        select p.series, p.session, p.game, p.round, p.player, p.agent, p.map, p.side, p.began, a.ability
        from player_rounds p
        join (select agent, ability from player_rounds join casts using (series, session, game, round, player)
              where kind = $kind and began < $cut group by all having count(*) >= 200) a using (agent)""",
    "operator": """
        select series, session, game, round, player, 'any' as agent, map, side, began, 'operator' as ability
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
split as (select *, min(began) over (partition by series) >= $cut as later from chances),
rounds as (select {setup}, count(*) filter (not later) as n0, count(*) filter (later) as n1
           from split group by all),
hits as (select {setup}, cx, cy, count(*) filter (not later) as k0, count(*) filter (later) as k1
         from split join events using (series, session, game, round, player, ability) group by all),
league_rounds as (select agent, map, side, ability, sum(n0) as n from rounds group by all),
league_hits as (select agent, map, side, ability, cx, cy, sum(k0) as k from hits group by all)
select {setup}, cx, cy, coalesce(h.k0, 0) as k0, coalesce(h.k1, 0) as k1, r.n0, r.n1,
       (lh.k - coalesce(h.k0, 0)) / nullif(lr.n - r.n0, 0) as others
from rounds r
join league_hits lh using (agent, map, side, ability)
join league_rounds lr using (agent, map, side, ability)
left join hits h using ({setup}, cx, cy)
where r.n0 >= $earlier and r.n1 >= $later and lh.k > 0
"""


def cutoff(con, share=0.7):
    return con.execute("select quantile_disc(began, $s) from round_info", {"s": share}).fetchall()[0][0]


def later_leagues(con, cut):
    """Names the leagues the held-out matches come from."""
    query = f"select distinct {LEAGUE} as league from round_info where began >= $cut order by league"
    return [r[0] for r in con.execute(query, {"cut": cut}).fetchall()]


def habits(con, kind, cut, cell=1000, earlier=10, later=8):
    group = "operator" if kind == "operator" else "utility"
    query = QUERY.format(chances=CHANCES[group], events=EVENTS[group], setup=SETUP)
    return con.execute(query, {"kind": kind, "cut": cut, "cell": cell, "earlier": earlier, "later": later}).df()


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


def errors(frame, weight=12.0, draws=500, seed=0):
    """Compares three forecasts of the later rate, resampling players for the interval."""
    frame = frame[frame.others.notna() & ((frame.k0 / frame.n0 >= 0.3) | (frame.others >= 0.3))]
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


def main():
    parser = argparse.ArgumentParser(description="Do habits from earlier matches hold in later ones?")
    parser.add_argument("--cell", type=int, default=1000)
    parser.add_argument("--share", type=float, default=0.7, help="share of rounds before the cutoff")
    args = parser.parse_args()
    with connect() as con:
        cut = cutoff(con, args.share)
        print("cutoff", cut)
        for kind in ("placeable", "recon", "smoke", "stall", "flash", "operator"):
            frame = habits(con, kind, cut, args.cell)
            print(f"\n{kind}")
            print(bands(frame).round(3).to_string(index=False))
            print({k: round(float(v), 4) for k, v in (errors(frame) or {}).items()})


if __name__ == "__main__":
    main()
