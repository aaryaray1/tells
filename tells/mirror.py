import argparse
import json

import numpy as np
import pandas as pd

from tells.abilities import CATALOGUE
from tells.backtest import LEAGUE, cutoff
from tells.config import CACHE_DIR
from tells.scout import COLUMNS, sample
from tells.sites import save, split
from tells.store import connect

RESULT_PATH = CACHE_DIR / "mirror_test.json"
TRADE_SECONDS = 5
EARLY_SECONDS = 20
MIN_CHANCES = 30
MIN_SERIES = 3
MIN_PEER_CHANCES = 100
MIN_PEER_SERIES = 5
MIN_TEAM_CHANCES = 150
METRICS = ("untraded", "early", "unused")
GAME = ["series", "session", "game"]
ROUND = [*GAME, "round"]

# Never held in twos, so one charge at the barrier drop and no later cast means it was never used
SINGLE_USE = (
    "aftershock", "barrier-mesh", "barrier-orb", "blaze", "boom-bot", "contingency", "fakeout", "fast-lane", "frag-ment",
    "hot-hands", "incendiary", "light-speed", "meddle", "mosh-pit", "owl-drone", "paranoia", "pick-me-up", "poison-cloud",
    "relay-bolt", "saturate", "seize", "snake-bite", "special-delivery", "stealth-drone", "stim-beacon", "storm-surge",
    "trailblazer", "updraft",
)

DEATHS = f"""
select {LEAGUE} as league, k.series, k.session, k.game, k.round, k.t, k.kind, k.killer, k.vx as x, k.vy as y,
       p.player, p.name, p.team, p.map, p.side, p.agent, p.patch, p.composition, p.began
from kills k join player_rounds p using (series, session, game, round)
where k.victim = p.player
"""
TRADES = f"""
with deaths as ({DEATHS}),
answers as (select k.series, k.session, k.game, k.round, k.t, k.victim, p.player, p.team
            from kills k join player_rounds p using (series, session, game, round)
            where k.kind = 'kill' and k.killer = p.player)
select d.*, not exists (
    select 1 from answers a
    where a.series = d.series and a.session = d.session and a.game = d.game and a.round = d.round
      and a.victim = d.killer and a.team = d.team and a.player <> d.player
      and a.t between d.t and d.t + $window) as untraded
from deaths d
"""
HELD = f"""
with deaths as ({DEATHS} qualify row_number() over (partition by k.series, k.session, k.game, k.round, p.player
                                                    order by k.t desc) = 1)
select d.*, c.ability, not exists (
    select 1 from casts u
    where u.series = d.series and u.session = d.session and u.game = d.game and u.round = d.round
      and u.player = d.player and u.ability = c.ability and u.t between 0 and d.t) as unused
from deaths d join charges c using (series, session, game, round, player)
where c.held = 1 and list_contains($single, c.ability)
"""


def load(con):
    """Returns one table per metric, with a row for every chance and whether it went wrong."""
    deaths = con.execute(TRADES, {"window": TRADE_SECONDS}).df()
    held = con.execute(HELD, {"single": list(SINGLE_USE)}).df()
    kills = deaths[deaths.kind == "kill"]
    return {
        "untraded": prepare(kills.assign(bad=kills.untraded, group=alike(kills))),
        "early": prepare(deaths.assign(bad=deaths.t < EARLY_SECONDS, group=alike(deaths))),
        "unused": prepare(held.assign(bad=held.unused, group=alike(held) + held.ability)),
    }


def alike(table):
    return table.league + table["map"] + table.side


def prepare(table):
    """Adds quick ids and how often other teams go wrong in the same league, map, side and ability."""
    ids = {"round_id": table.groupby(ROUND).ngroup(), "game_id": table.groupby(GAME).ngroup(),
           "group": table.groupby("group").ngroup()}
    table = table.assign(bad=table.bad.astype(float), **ids)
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
    return table[keep]


def rivals(table, rows):
    """Returns what other teams did in the groups these rows come from."""
    return table[table.group.isin(rows.group.unique()) & ~table.team.isin(rows.team.unique())]


def counts(rows):
    return {"hits": int(rows.bad.sum()), "chances": len(rows), "rounds": int(rows.round_id.nunique()),
            "maps": int(rows.game_id.nunique()), "rate": float(rows.bad.mean()) if len(rows) else None}


def tally(rows, groups):
    """Sums misses and chances into one row per series and one column per group."""
    codes, series = pd.factorize(rows.series)
    places = groups.get_indexer(rows.group)
    missed, tried = np.zeros((len(series), len(groups))), np.zeros((len(series), len(groups)))
    np.add.at(missed, (codes, places), rows.bad.to_numpy())
    np.add.at(tried, (codes, places), 1)
    return missed, tried


def redraw(table, draws, rng):
    missed, tried = table
    weights = rng.multinomial(len(missed), np.full(len(missed), 1 / len(missed)), size=draws).astype(float)
    return weights @ missed, weights @ tried


def gap_interval(rows, others, draws=1000, seed=0):
    """Resamples whole series on both sides, so thin peer groups widen the interval."""
    groups, rng = pd.Index(others.group.unique()), np.random.default_rng(seed)
    ours, theirs = tally(rows, groups), tally(others, groups)
    base = theirs[0].sum(axis=0) / theirs[1].sum(axis=0)
    missed, tried = redraw(ours, draws, rng)
    peer_missed, peer_tried = redraw(theirs, draws, rng)
    rates = np.divide(peer_missed, peer_tried, out=np.tile(base, (draws, 1)), where=peer_tried > 0)
    low, high = np.percentile((missed - tried * rates).sum(axis=1) / tried.sum(axis=1), [2.5, 97.5])
    return float(low), float(high)


def compare(table, rows):
    """Compares a team with its peers, keeping the team's full record even where nobody else can be matched."""
    matched = rows[rows.peers.notna()]
    others = rivals(table, matched)
    out = {**counts(rows), "matched": len(matched), "others": counts(others), "matchedRate": None, "peers": None,
           "low": None, "high": None, "verdict": "thin"}
    if len(matched) == 0:
        return out
    low, high = gap_interval(matched, others)
    out |= {"matchedRate": float(matched.bad.mean()), "peers": float(matched.peers.mean()), "low": low, "high": high}
    enough = (len(matched) >= MIN_CHANCES and matched.series.nunique() >= MIN_SERIES
              and len(others) >= MIN_PEER_CHANCES and others.series.nunique() >= MIN_PEER_SERIES)
    if enough:
        out["verdict"] = "worse" if low > 0 else "better" if high < 0 else "level"
    return out


def brief(table, rows):
    matched = rows[rows.peers.notna()]
    return {**counts(rows), "peers": float(matched.peers.mean()) if len(matched) else None,
            "others": counts(rivals(table, matched))}


def people(table, rows, limit=6):
    out = [{"player": player, "name": group["name"].iloc[-1], **brief(table, group)}
           for player, group in rows.sort_values("began").groupby("player")]
    return sorted(out, key=lambda p: -p["chances"])[:limit]


def heat(rows, size):
    spots = rows[(rows.bad == 1) & rows.x.notna()]
    cells = spots[ROUND].assign(cx=(spots.x // size).astype(int), cy=(spots.y // size).astype(int)).drop_duplicates()
    return [{"cx": int(cx), "cy": int(cy), "rounds": int(n)} for (cx, cy), n in cells.groupby(["cx", "cy"]).size().items()]


def abilities(table, rows, limit=5, least=10):
    out = [{"ability": CATALOGUE[key].name if key in CATALOGUE else key, **brief(table, group)}
           for key, group in rows.groupby("ability") if len(group) >= least]
    return sorted((a for a in out if a["peers"] is not None), key=lambda a: a["peers"] - a["rate"])[:limit]


def report(con, tables, filters, size=250):
    out = []
    for name in METRICS:
        table = tables[name]
        here = chosen(table, filters)
        out.append({
            "metric": name, "here": compare(table, here),
            "everywhere": compare(table, chosen(table, filters, skip=("map",))),
            "people": people(table, here), "heat": heat(here, size),
            "abilities": abilities(table, here) if name == "unused" else [],
        })
    return {"sample": sample(con, filters), "metrics": out, "heatSize": size,
            "tradeSeconds": TRADE_SECONDS, "earlySeconds": EARLY_SECONDS}


def persistence(table, cut, least=MIN_TEAM_CHANCES, draws=1000, seed=0):
    """Checks whether teams that were worse than their peers before the cutoff still are after it."""
    dates = table.groupby("series").began.agg(series_began="min", series_ended="max")
    parts, halves = [], []
    for half in split(table.drop(columns="peers").join(dates, on="series"), cut):
        half = prepare(half)
        half = half[half.peers.notna()]
        gaps = (half.bad - half.peers).groupby(half.team).agg(["mean", "count"])
        parts.append(gaps[gaps["count"] >= least]["mean"])
        halves.append(half)
    both = pd.concat(parts, axis=1, join="inner", keys=["earlier", "later"])
    if len(both) < 8 or both.round(9).nunique().min() < 2:
        return None
    values = both.to_numpy()
    picks = np.random.default_rng(seed).integers(0, len(both), (draws, len(both)))
    with np.errstate(invalid="ignore", divide="ignore"):
        redrawn = np.array([np.corrcoef(values[p].T)[0, 1] for p in picks])
    low, high = np.percentile(redrawn[np.isfinite(redrawn)], [2.5, 97.5])
    worst = both[both.earlier >= both.earlier.quantile(0.75)]
    later = halves[1]
    return {"teams": len(both), "leagues": sorted(later[later.team.isin(both.index)].league.unique()),
            "correlation": float(both.earlier.corr(both.later)), "low": float(low), "high": float(high),
            "worstTeams": len(worst), "worstEarlier": float(worst.earlier.mean()), "worstLater": float(worst.later.mean())}


def main():
    argparse.ArgumentParser(description="Do a team's weak spots carry over to later matches?").parse_args()
    with connect() as con:
        cut, tables = cutoff(con), load(con)
    result = {"cutoff": str(cut.date()), "metrics": {name: persistence(tables[name], cut) for name in METRICS}}
    save(result, RESULT_PATH)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
