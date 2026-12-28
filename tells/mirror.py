import argparse
import json
from dataclasses import replace

import numpy as np
import pandas as pd

from tells.abilities import CATALOGUE
from tells.backtest import SPANS, cutoffs, dates
from tells.results import save
from tells.scout import COLUMNS, leagues_played, sample
from tells.sites import split
from tells.store import LEAGUE, connect

TRADE_SECONDS = 5
EARLY_SECONDS = 20
MIN_CHANCES = 30
MIN_SERIES = 3
MIN_GROUP_CHANCES = 20
MIN_PEER_CHANCES = 100
MIN_PEER_SERIES = 5
MIN_TEAM_CHANCES = 150
METRICS = ("untraded", "early", "unused")
FEWEST_TEAMS = 8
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
                                                    order by k.t desc) = 1),
final as (select d.* from deaths d where not exists (
    select 1 from revives v
    where v.series = d.series and v.session = d.session and v.game = d.game and v.round = d.round
      and v.player = d.player and v.t >= d.t))
select d.*, c.ability, not exists (
    select 1 from casts u
    where u.series = d.series and u.session = d.session and u.game = d.game and u.round = d.round
      and u.player = d.player and u.ability = c.ability and u.t >= 0) as unused
from final d join charges c using (series, session, game, round, player)
where c.held = 1 and list_contains($single, c.ability)
"""


def load(con):
    """Returns one table per metric, with a row for every chance and whether it went wrong."""
    dates = con.execute(SPANS).df()
    deaths = con.execute(TRADES, {"window": TRADE_SECONDS}).df().merge(dates, on="series")
    held = con.execute(HELD, {"single": list(SINGLE_USE)}).df().merge(dates, on="series")
    kills = deaths[deaths.kind == "kill"]
    return {
        "untraded": prepare(kills.assign(bad=kills.untraded, group=alike(kills))),
        "early": prepare(deaths.assign(bad=deaths.t < EARLY_SECONDS, group=alike(deaths))),
        "unused": prepare(held.assign(bad=held.unused, group=alike(held) + held.ability)),
    }


def alike(table):
    return table.league + table["map"] + table.side


def prepare(table, least=MIN_GROUP_CHANCES, matches=MIN_PEER_SERIES):
    """Adds quick ids and other teams' rate in the same group, left empty where they played too little."""
    ids = {"round_id": table.groupby(ROUND).ngroup(), "game_id": table.groupby(GAME).ngroup(),
           "group": table.groupby("group").ngroup()}
    table = table.assign(bad=table.bad.astype(float), **ids)
    whole = table.groupby("group").agg(bad=("bad", "sum"), tried=("bad", "size"), series=("series", "nunique"))
    pairs = table[["group", "team", "series"]].drop_duplicates()
    alone = pairs[~pairs.duplicated(["group", "series"], keep=False)].groupby(["group", "team"]).size()
    own = table.groupby(["group", "team"]).agg(bad=("bad", "sum"), tried=("bad", "size"))
    own["series"] = alone.reindex(own.index, fill_value=0)
    others = whole.reindex(own.index, level="group") - own
    enough = (others.tried >= max(least, 1)) & (others.series >= matches)
    return table.join((others.bad / others.tried).where(enough).rename("peers"), on=["group", "team"])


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
            "maps": int(rows.game_id.nunique()), "series": int(rows.series.nunique()),
            "rate": float(rows.bad.mean()) if len(rows) else None}


def tally(rows, series, groups):
    """Sums misses and chances into one row per series and one column per group."""
    places = (series.get_indexer(rows.series), groups.get_indexer(rows.group))
    missed, tried = np.zeros((len(series), len(groups))), np.zeros((len(series), len(groups)))
    np.add.at(missed, places, rows.bad.to_numpy())
    np.add.at(tried, places, 1)
    return missed, tried


def weigh(size, draws, rng):
    return rng.multinomial(size, np.full(size, 1 / size), size=draws).astype(float) if size else np.zeros((draws, 0))


def gap_interval(rows, others, draws=1000, seed=0):
    """Resamples whole series, giving a series both sides played the same weight on both."""
    ours, rng = pd.Index(rows.series.unique()), np.random.default_rng(seed)
    series = ours.append(pd.Index(others.series.unique()).difference(ours))
    groups = pd.Index(others.group.unique())
    weights = np.hstack([weigh(len(ours), draws, rng), weigh(len(series) - len(ours), draws, rng)])
    missed, tried = (weights @ part for part in tally(rows, series, groups))
    table = tally(others, series, groups)
    base = table[0].sum(axis=0) / table[1].sum(axis=0)
    peer_missed, peer_tried = (weights @ part for part in table)
    rates = np.divide(peer_missed, peer_tried, out=np.tile(base, (draws, 1)), where=peer_tried > 0)
    low, high = np.percentile((missed - tried * rates).sum(axis=1) / tried.sum(axis=1), [2.5, 97.5])
    return float(low), float(high)


def brief(table, rows):
    """Gives a full record, the part that can be compared, and what other teams did there."""
    matched = rows[rows.peers.notna()]
    return {**counts(rows), "matched": counts(matched), "others": counts(rivals(table, matched)),
            "peers": float(matched.peers.mean()) if len(matched) else None}


def compare(table, rows):
    out = {**brief(table, rows), "low": None, "high": None, "verdict": "thin"}
    ours, theirs = out["matched"], out["others"]
    if ours["chances"] == 0:
        return out
    matched = rows[rows.peers.notna()]
    out["low"], out["high"] = gap_interval(matched, rivals(table, matched))
    if (ours["chances"] >= MIN_CHANCES and ours["series"] >= MIN_SERIES
            and theirs["chances"] >= MIN_PEER_CHANCES and theirs["series"] >= MIN_PEER_SERIES):
        out["verdict"] = "worse" if out["low"] > 0 else "better" if out["high"] < 0 else "level"
    return out


def people(table, rows, limit=6):
    out = [{"player": player, "name": group["name"].iloc[-1], **brief(table, group)}
           for player, group in rows.sort_values("began").groupby("player")]
    return sorted(out, key=lambda p: -p["chances"])[:limit]


def heat(rows, size):
    spots = rows[(rows.bad == 1) & rows.x.notna() & rows.y.notna()]
    cells = spots[ROUND].assign(cx=(spots.x // size).astype(int), cy=(spots.y // size).astype(int)).drop_duplicates()
    return [{"cx": int(cx), "cy": int(cy), "rounds": int(n)} for (cx, cy), n in cells.groupby(["cx", "cy"]).size().items()]


def abilities(table, rows, limit=5, least=10):
    out = [{"ability": CATALOGUE[key].name if key in CATALOGUE else key, **brief(table, group)}
           for key, group in rows.groupby("ability")]
    out = [a for a in out if a["matched"]["chances"] >= least]
    return sorted(out, key=lambda a: a["peers"] - a["matched"]["rate"])[:limit]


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
    return {"sample": sample(con, filters), "leagues": leagues_played(con, replace(filters, map=None)), "metrics": out, "heatSize": size,
            "tradeSeconds": TRADE_SECONDS, "earlySeconds": EARLY_SECONDS}


def persistence(table, cut, **options):
    """Checks whether weak spots last, and whether that still holds without any single team."""
    found = lasting(table, cut, **options)
    if not found:
        return None
    weakest = floor_of(found)
    if weakest > 0:
        weakest = min(weakest, *(floor_of(lasting(table[table.team != team], cut, fewest=FEWEST_TEAMS - 1, **options))
                                 for team in table.team.unique()))
    return found | {"weakest": weakest}


def floor_of(found):
    """Gives the lower of the two bounds a lasting weakness needs above zero."""
    return min(found["low"], found["behind"]["low"]) if found and found["behind"] else 0.0


def lasting(table, cut, least=MIN_TEAM_CHANCES, draws=1000, seed=0, fewest=FEWEST_TEAMS, **peers):
    """Compares each team's gap to its peers before the cutoff with the gap after it."""
    parts, halves = [], []
    for half in split(table.drop(columns="peers"), cut):
        half = prepare(half, **peers)
        half = half[half.peers.notna()]
        gaps = (half.bad - half.peers).groupby(half.team).agg(["mean", "count"])
        parts.append(gaps[gaps["count"] >= least]["mean"])
        halves.append(half)
    both = pd.concat(parts, axis=1, join="inner", keys=["earlier", "later"])
    if len(both) < fewest or both.round(9).nunique().min() < 2:
        return None
    drawn = both.round(9).to_numpy()[np.random.default_rng(seed).integers(0, len(both), (draws, len(both)))]
    low, high = np.percentile([linked(teams) for teams in drawn], [2.5, 97.5])
    worst = both[both.earlier >= both.earlier.quantile(0.75)]
    earlier, later = (half[half.team.isin(both.index)] for half in halves)
    return {"teams": len(both), "leagues": sorted(later.league.unique()),
            "earlier": counts(earlier), "later": counts(later),
            "correlation": float(both.earlier.corr(both.later)), "low": float(low), "high": float(high),
            "worstTeams": len(worst), "worstEarlier": float(worst.earlier.mean()), "worstLater": float(worst.later.mean()),
            "behind": still_behind(both, halves[1])}


def linked(teams):
    """Correlates earlier with later gaps. A draw where either never varies shows no link, so it counts as zero."""
    return 0.0 if np.ptp(teams, axis=0).min() < 1e-9 else np.corrcoef(teams.T)[0, 1]


def still_behind(both, later_half, draws=2000, seed=0):
    """Measures how far teams that trailed their peers earlier still trail them later, resampling teams."""
    behind = both[both.earlier.round(9) > 0]
    if len(behind) < 2:
        return None
    later = behind.later.to_numpy()
    drawn = later[np.random.default_rng(seed).integers(0, len(later), (draws, len(later)))].mean(axis=1)
    low, high = np.percentile(drawn, [2.5, 97.5])
    return {**counts(later_half[later_half.team.isin(behind.index)]), "teams": len(behind), "earlier": float(behind.earlier.mean()), "later": float(later.mean()), "low": float(low), "high": float(high)}


def by_league(table, cuts, **options):
    found = {league: persistence(table[table.league == league], cut, **options) for league, cut in cuts.items()}
    return {league: test for league, test in found.items() if test}


def main():
    argparse.ArgumentParser(description="Do a team's weak spots carry over to later matches?").parse_args()
    with connect() as con:
        cuts, tables = cutoffs(con), load(con)
        result = {"cutoffs": dates(cuts), "metrics": {name: by_league(tables[name], cuts) for name in METRICS}}
        save(con, "mirror", result)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
