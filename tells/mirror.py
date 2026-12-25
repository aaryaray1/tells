import argparse
import json

import numpy as np
import pandas as pd

from tells.abilities import CATALOGUE
from tells.backtest import LEAGUE, cutoff, later_leagues
from tells.config import CACHE_DIR
from tells.scout import COLUMNS, sample
from tells.sites import save, split
from tells.store import connect

RESULT_PATH = CACHE_DIR / "mirror_test.json"
TRADE_SECONDS = 5
EARLY_SECONDS = 20
MIN_CHANCES = 30
MIN_TEAM_CHANCES = 150
METRICS = ("untraded", "early", "unused")
GAME = ["series", "session", "game"]
ROUND = [*GAME, "round"]

# Bought once per round, so a charge at the barrier drop and no later cast means it was never used
SINGLE_USE = (
    "aftershock", "barrier-mesh", "barrier-orb", "blaze", "boom-bot", "contingency", "fakeout", "fast-lane", "frag-ment",
    "hot-hands", "incendiary", "light-speed", "meddle", "mosh-pit", "owl-drone", "paranoia", "pick-me-up", "poison-cloud",
    "regrowth", "relay-bolt", "saturate", "seize", "snake-bite", "special-delivery", "stealth-drone", "stim-beacon",
    "storm-surge", "trailblazer", "undercut", "updraft",
)

DEATHS = f"""
select {LEAGUE} as league, k.series, k.session, k.game, k.round, k.t, k.killer, k.vx as x, k.vy as y, p.player,
       p.name, p.team, p.map, p.side, p.agent, p.patch, p.composition, p.began
from kills k join player_rounds p using (series, session, game, round)
where k.kind = 'kill' and k.victim = p.player
"""
TRADES = f"""
with deaths as ({DEATHS}),
answers as (select k.series, k.session, k.game, k.round, k.t, k.victim, p.team
            from kills k join player_rounds p using (series, session, game, round)
            where k.kind = 'kill' and k.killer = p.player)
select d.*, not exists (
    select 1 from answers a
    where a.series = d.series and a.session = d.session and a.game = d.game and a.round = d.round
      and a.victim = d.killer and a.team = d.team and a.t between d.t and d.t + $window) as untraded
from deaths d
"""
HELD = f"""
with deaths as ({DEATHS})
select d.*, c.ability, not exists (
    select 1 from casts u
    where u.series = d.series and u.session = d.session and u.game = d.game and u.round = d.round
      and u.player = d.player and u.ability = c.ability and u.t between 0 and d.t) as unused
from deaths d join charges c using (series, session, game, round, player)
where c.held > 0 and list_contains($single, c.ability)
"""


def load(con):
    """Returns one table per metric, with a row for every chance and whether it went wrong."""
    deaths = con.execute(TRADES, {"window": TRADE_SECONDS}).df()
    held = con.execute(HELD, {"single": list(SINGLE_USE)}).df()
    alike, alike_held = (t.league + t["map"] + t.side for t in (deaths, held))
    tables = {
        "untraded": deaths.assign(bad=deaths.untraded, group=alike),
        "early": deaths.assign(bad=deaths.t < EARLY_SECONDS, group=alike),
        "unused": held.assign(bad=held.unused, group=alike_held + held.ability),
    }
    return {name: with_peers(table.assign(bad=table.bad.astype(float))) for name, table in tables.items()}


def with_peers(table):
    """Adds how often other teams go wrong in the same group: league, map, side and any ability."""
    whole = table.groupby("group").bad.agg(["sum", "count"])
    own = table.groupby(["group", "team"]).bad.agg(["sum", "count"])
    others = own.rsub(whole.reindex(own.index, level="group"))
    peers = (others["sum"] / others["count"].where(others["count"] > 0)).rename("peers")
    return table.join(peers, on=["group", "team"])


def chosen(table, filters, skip=()):
    keep = table.team == filters.team
    for column in COLUMNS:
        value = getattr(filters, column)
        if column not in skip and column != "team" and value is not None:
            keep &= table[column] == value
    return table[keep & table.peers.notna()]


def compare(rows, draws=1000, seed=0):
    """Compares a team with its peers, resampling whole series for the interval."""
    if len(rows) == 0:
        return {"hits": 0, "chances": 0, "maps": 0, "rate": None, "peers": None, "low": None, "high": None, "verdict": "thin"}
    gaps = (rows.bad - rows.peers).groupby(rows.series).agg(["sum", "count"])
    picks = np.random.default_rng(seed).integers(0, len(gaps), (draws, len(gaps)))
    totals, counts = gaps["sum"].to_numpy(), gaps["count"].to_numpy()
    low, high = np.percentile(totals[picks].sum(axis=1) / counts[picks].sum(axis=1), [2.5, 97.5])
    thin = len(rows) < MIN_CHANCES or len(gaps) < 3
    verdict = "thin" if thin else "worse" if low > 0 else "better" if high < 0 else "level"
    return {"hits": int(rows.bad.sum()), "chances": len(rows), "maps": len(rows[GAME].drop_duplicates()),
            "rate": float(rows.bad.mean()), "peers": float(rows.peers.mean()),
            "low": float(low), "high": float(high), "verdict": verdict}


def people(rows, limit=6):
    out = [{"player": player, "name": group["name"].iloc[-1], "hits": int(group.bad.sum()), "chances": len(group),
            "rate": float(group.bad.mean()), "peers": float(group.peers.mean())}
           for player, group in rows.sort_values("began").groupby("player")]
    return sorted(out, key=lambda p: -p["chances"])[:limit]


def heat(rows, size):
    spots = rows[(rows.bad == 1) & rows.x.notna()]
    cells = spots[ROUND].assign(cx=(spots.x // size).astype(int), cy=(spots.y // size).astype(int)).drop_duplicates()
    return [{"cx": int(cx), "cy": int(cy), "rounds": int(n)} for (cx, cy), n in cells.groupby(["cx", "cy"]).size().items()]


def abilities(rows, limit=5):
    counts = rows.groupby("ability").agg(hits=("bad", "sum"), chances=("bad", "count"), peers=("peers", "mean"))
    counts = counts[counts.chances >= 10].assign(gap=lambda c: c.hits / c.chances - c.peers)
    return [{"ability": CATALOGUE[key].name if key in CATALOGUE else key, "hits": int(r.hits), "chances": int(r.chances),
             "peers": float(r.peers)} for key, r in counts.sort_values("gap", ascending=False).head(limit).iterrows()]


def report(con, tables, filters, size=250):
    out = []
    for name in METRICS:
        here = chosen(tables[name], filters)
        out.append({
            "metric": name, "here": compare(here), "everywhere": compare(chosen(tables[name], filters, skip=("map",))),
            "people": people(here), "heat": heat(here, size),
            "abilities": abilities(here) if name == "unused" else [],
        })
    return {"sample": sample(con, filters), "metrics": out, "heatSize": size,
            "tradeSeconds": TRADE_SECONDS, "earlySeconds": EARLY_SECONDS}


def persistence(table, cut, least=MIN_TEAM_CHANCES, draws=1000, seed=0):
    """Checks whether teams that were worse than their peers before the cutoff still are after it."""
    dates = table.groupby("series").began.agg(series_began="min", series_ended="max")
    parts = []
    for half in split(table.drop(columns="peers").join(dates, on="series"), cut):
        half = with_peers(half)
        gaps = (half.bad - half.peers).groupby(half.team).agg(["mean", "count"])
        parts.append(gaps[gaps["count"] >= least]["mean"])
    both = pd.concat(parts, axis=1, join="inner", keys=["earlier", "later"])
    if len(both) < 8:
        return None
    values = both.to_numpy()
    picks = np.random.default_rng(seed).integers(0, len(both), (draws, len(both)))
    low, high = np.nanpercentile([np.corrcoef(values[p].T)[0, 1] for p in picks], [2.5, 97.5])
    worst = both[both.earlier >= both.earlier.quantile(0.75)]
    return {"teams": len(both), "correlation": float(both.earlier.corr(both.later)), "low": float(low), "high": float(high),
            "worstTeams": len(worst), "worstEarlier": float(worst.earlier.mean()), "worstLater": float(worst.later.mean())}


def main():
    argparse.ArgumentParser(description="Do a team's weak spots carry over to later matches?").parse_args()
    with connect() as con:
        cut, tables = cutoff(con), load(con)
        leagues = later_leagues(con, cut)
    result = {"cutoff": str(cut.date()), "leagues": leagues, "metrics": {name: persistence(tables[name], cut) for name in METRICS}}
    save(result, RESULT_PATH)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
