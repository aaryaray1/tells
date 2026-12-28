import argparse
import json
from dataclasses import replace

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

from tells.backtest import SPANS, cutoffs, dates, open_maps
from tells.habits import expected_rate
from tells.results import save
from tells.scout import ROUND_KEY, leagues_played, rows, sample
from tells.store import LEAGUE, connect

READ_AT = 10
PLANT_GAP = 5
MIN_TRAIN = 150
MIN_PEERS = 30
CLEAR = 0.5
ROUND = ["series", "session", "game", "round"]
FORECASTS = ("league", "team", "lean", "general", "table", "model")

# Site callout centres from valorant-api.com, in game units
SITES = {
    "abyss": {"A": (4300, -200), "B": (-4425, -1175)},
    "ascent": {"A": (6154, -6626), "B": (-2344, -7549)},
    "bind": {"A": (10748, 2664), "B": (11108, -4831)},
    "breeze": {"A": (4825, 6325), "B": (6450, -5650)},
    "corrode": {"A": (3458, -1825), "B": (-2717, -1175)},
    "fracture": {"A": (8126, 3374), "B": (8178, -5942)},
    "haven": {"A": (6309, -9226), "B": (1885, -9231), "C": (-2378, -9011)},
    "icebox": {"A": (-6400, 3200), "B": (1725, 2575)},
    "lotus": {"A": (7736, 5557), "B": (6368, 668), "C": (6677, -4266)},
    "pearl": {"A": (6614, 5570), "B": (5800, -2850)},
    "split": {"A": (6589, -6761), "B": (-2167, -6265)},
    "summit": {"A": (7675, 11600), "B": (8550, 1375)},
    "sunset": {"A": (1000, 3200), "B": (-600, -5850)},
}

PLANTS = f"""
with spans as ({SPANS})
select series, session, game, round, attack as team, {LEAGUE} as circuit, series_began, series_ended, plant_x, plant_y
from round_info join spans using (series)
where map = $map and plant_x is not null and plant_y is not null and plant_t >= $at + $gap
"""
ATTACKED = f"""
with spans as ({SPANS})
select distinct map, attack from round_info join spans using (series) where series_ended < $cut
"""
SPOTS = """
with attackers as (select series, session, game, round, player from player_rounds
                   where map = $map and side = 'attacker'),
latest as (select series, session, game, round, player, max(p.t) as seen,
                  arg_max(p.x, p.t) as x, arg_max(p.y, p.t) as y
           from positions p join attackers using (series, session, game, round, player)
           where p.t between 0 and $at and isfinite(p.x::double) and isfinite(p.y::double) group by all),
deaths as (select series, session, game, round, victim as player, max(t) as died from kills where t <= $at group by all)
select latest.* exclude (seen) from latest left join deaths using (series, session, game, round, player)
where died is null or seen > died
"""
CASTS = """
with thrown as (select series, session, game, round, player, c.t
                from casts c join player_rounds r using (series, session, game, round, player)
                where r.map = $map and r.side = 'attacker' and c.t between 0 and $at)
select t.series, t.session, t.game, t.round, p.x, p.y
from thrown t asof join (select * from positions semi join thrown using (series, session, game, round, player) where t <= $at
  and isfinite(x::double) and isfinite(y::double)) p
  on t.series = p.series and t.session = p.session and t.game = p.game and t.round = p.round
 and t.player = p.player and t.t >= p.t
"""
LATE_PLANTS = """
select count(*) from round_info
where plant_t >= $at + $gap and ({key}) in (select ({key}) from player_rounds where {where})
"""


def distances(frame, centres, x="x", y="y"):
    spots = frame[[x, y]].to_numpy(float)
    return np.linalg.norm(spots[:, None] - np.array(list(centres.values()), float)[None], axis=2)


def label_sites(frame, centres, x, y):
    return np.array(list(centres))[distances(frame, centres, x, y).argmin(axis=1)]


def early_shape(spots, casts, centres):
    """Describes where the attackers are, one row per round."""
    names = list(centres)
    far = distances(spots, centres)
    each = spots[ROUND].copy()
    for i, name in enumerate(names):
        each[f"mean_{name}"] = each[f"closest_{name}"] = far[:, i]
        each[f"near_{name}"] = far.argmin(axis=1) == i
    how = {f"{part}_{n}": rule for n in names
           for part, rule in (("mean", "mean"), ("closest", "min"), ("near", "sum"))}
    shape = each.groupby(ROUND).agg(how)
    thrown = casts[ROUND].copy()
    nearest = distances(casts, centres).argmin(axis=1)
    for i, name in enumerate(names):
        thrown[f"casts_{name}"] = nearest == i
    shape = shape.join(thrown.groupby(ROUND).sum()).fillna(0)
    near = shape[[f"near_{n}" for n in names]].to_numpy(float)
    mean = shape[[f"mean_{n}" for n in names]].to_numpy(float)
    shape["lean"] = np.array(names)[(near - mean / 1e6).argmax(axis=1)]
    shape["lean_count"] = near.max(axis=1).astype(int)
    return shape


def late_plants(con, name, at=READ_AT):
    """Returns every plant after the read with its site, whether or not the attackers' spots are known."""
    plants = con.execute(PLANTS, {"map": name, "at": at, "gap": PLANT_GAP}).df()
    return plants.assign(site=label_sites(plants, SITES[name], "plant_x", "plant_y") if len(plants) else [])


def early_reads(con, name, at=READ_AT):
    """Returns planted rounds with their site and early shape, and the attackers' spots behind them."""
    centres, plants = SITES[name], late_plants(con, name, at)
    if plants.empty:
        return plants.assign(lean=[]), pd.DataFrame(columns=[*ROUND, "player", "x", "y"])
    spots = con.execute(SPOTS, {"map": name, "at": at}).df()
    casts = con.execute(CASTS, {"map": name, "at": at}).df()
    return plants.merge(early_shape(spots, casts, centres), left_on=ROUND, right_index=True), spots


def share_table(rounds, sites, team, lean):
    """Splits a team's plants by site and blends them with what other teams do from the same lean."""
    same = rounds[rounds.lean == lean]
    ours, theirs = same[same.team == team], same[same.team != team]
    out = []
    for site in sites:
        hits, others = int((ours.site == site).sum()), int((theirs.site == site).sum())
        league = others / len(theirs) if len(theirs) else None
        out.append({"site": site, "hits": hits, "othersHits": others, "others": league,
                    "expected": None if league is None else expected_rate(hits, len(ours), league)})
    return {"lean": lean, "rounds": len(ours), "maps": games_in(ours), "othersRounds": len(theirs),
            "othersMaps": games_in(theirs), "sites": out}


def games_in(rounds):
    return len(rounds[["series", "session", "game"]].drop_duplicates())


def heat_cells(spots, sites, size):
    cells = spots[[*ROUND, "site"]].assign(cx=(spots.x // size).astype(int), cy=(spots.y // size).astype(int))
    counts = cells.drop_duplicates().groupby(["site", "cx", "cy"]).size()
    return {site: [{"cx": int(cx), "cy": int(cy), "rounds": int(n)} for (s, cx, cy), n in counts.items() if s == site]
            for site in sites}


def site_reads(con, filters, early, size=250):
    """Shows what each early lean led to, for this team and for everyone else."""
    rounds, spots = early
    sites = list(SITES[filters.map])
    attack = replace(filters, side="attacker")
    where, params = attack.where()
    wanted = rows(con, f"select distinct {ROUND_KEY} from player_rounds where {where}", params)
    wanted = pd.DataFrame(wanted, columns=ROUND).astype(rounds[ROUND].dtypes.to_dict())
    ours = rounds.merge(wanted, on=ROUND)
    pool = pd.concat([ours, rounds[rounds.team != filters.team]])
    seen = spots.merge(ours[[*ROUND, "site"]], on=ROUND)
    planted = con.execute(LATE_PLANTS.format(key=ROUND_KEY, where=where),
                          params | {"at": READ_AT, "gap": PLANT_GAP}).fetchall()[0][0]
    return {
        "sample": sample(con, attack), "leagues": leagues_played(con, attack), "at": READ_AT, "sites": sites, "planted": planted, "readable": len(ours),
        "mix": [{"site": s, "rounds": int((ours.site == s).sum())} for s in sites],
        "leans": [share_table(pool, sites, filters.team, lean) for lean in sites],
        "heat": heat_cells(seen, sites, size), "heatSize": size, "centres": SITES[filters.map],
    }


def call(table):
    """Names the site to expect after a lean, or nothing when other teams' plants don't settle it."""
    total, hits = table["othersRounds"], sorted((s["othersHits"] for s in table["sites"]), reverse=True)
    if total < MIN_PEERS or hits[0] < CLEAR * total or hits[0] == hits[1]:
        return None
    return max(table["sites"], key=lambda s: s["othersHits"])["site"]


def favourite(frame, fallback):
    return frame.site.mode().iloc[0] if len(frame) else fallback


def squared_error(shares, actual):
    return sum((share - (site == actual)) ** 2 for site, share in shares.items())


def forecast(train, test, sites, plants):
    """Predicts each later round's site using earlier rounds only. The usual sites come from every earlier plant."""
    league = favourite(plants, sites[0])
    teams = {t: favourite(g, league) for t, g in plants.groupby("team")}
    overall = {s: float((train.site == s).mean()) for s in sites}
    tables, general, peers, made = {}, {}, {}, {}
    for key in set(zip(test.team, test.lean, strict=True)):
        table = share_table(train, sites, *key)
        peers[key], made[key] = table["othersRounds"], call(table) is not None
        tables[key] = {s["site"]: s["expected"] for s in table["sites"]} if peers[key] else overall
        general[key] = {s["site"]: s["others"] for s in table["sites"]} if peers[key] else overall
    keys = list(zip(test.team, test.lean, strict=True))
    features = [c for c in train if c.split("_")[0] in ("mean", "closest", "near", "casts")]
    model = HistGradientBoostingClassifier(max_iter=150, learning_rate=0.05, max_leaf_nodes=8, random_state=0)
    model.fit(train[features], train.site)
    return pd.DataFrame({
        "league": league, "team": [teams.get(t, league) for t in test.team], "lean": test.lean,
        "general": [max(general[k], key=general[k].get) for k in keys],
        "table": [max(tables[k], key=tables[k].get) for k in keys],
        "model": model.predict(test[features]),
        "peers": [peers[k] for k in keys], "called": [made[k] for k in keys],
        "general_error": [squared_error(general[k], site) for k, site in zip(keys, test.site, strict=True)],
        "table_error": [squared_error(tables[k], site) for k, site in zip(keys, test.site, strict=True)],
    }, index=test.index)


def gain_interval(right, series, better, worse, draws=1000, seed=0):
    """Resamples whole series, since rounds in one match are not independent."""
    gap = (right[better].astype(float) - right[worse].astype(float)).groupby(np.asarray(series)).agg(["sum", "count"])
    picks = np.random.default_rng(seed).integers(0, len(gap), (draws, len(gap)))
    totals, counts = gap["sum"].to_numpy(), gap["count"].to_numpy()
    low, high = np.percentile(totals[picks].sum(axis=1) / counts[picks].sum(axis=1), [2.5, 97.5])
    return {"gain": float(totals.sum() / counts.sum()), "low": float(low), "high": float(high)}


def score(right, series):
    return {"rounds": len(right), "series": int(pd.Series(np.asarray(series)).nunique()),
            "leagues": sorted(right["circuit"].unique()), "withPeers": int((right["peers"] > 0).sum()),
            "correct": {name: int(right[name].sum()) for name in FORECASTS},
            **{name: float(right[name].mean()) for name in FORECASTS}}


def split(rounds, cut):
    """Splits by whole series and drops any series that spans the cutoff."""
    return rounds[rounds.series_ended < cut], rounds[rounds.series_began >= cut]


def on_offer(con, cut):
    """Lists each map and team the Brief could have shown on attack before a date."""
    maps = open_maps(con, cut)
    return {(name, team) for name, team in con.execute(ATTACKED, {"cut": cut}).fetchall() if name in maps}


def run(con, at=READ_AT):
    """Tests each league from its own date, learning from every earlier match in any league."""
    reads, cuts = {name: early_reads(con, name, at)[0] for name in SITES}, cutoffs(con)
    plants = {name: late_plants(con, name, at) for name in SITES}
    found = {league: run_league(reads, plants, league, cut, on_offer(con, cut)) for league, cut in cuts.items()}
    found = {league: test for league, test in found.items() if test}
    return {"at": at, "cutoffs": dates(cuts), "leagues": found}


def over_usual(every):
    """Scores the forecast against the map's usual site, only where the Brief would name a site."""
    ready = every[every.called]
    if ready.empty:
        return None
    return {**gain_interval(ready, ready.series, "general", "league"), "rounds": len(ready), "series": int(ready.series.nunique()),
            "right": int(ready.general.sum()), "usual": int(ready.league.sum()),
            "maps": {name: len(rows) for name, rows in ready.groupby("map")}}


def run_league(reads, plants, league, cut, offered):
    """Tests one league. A call counts only for a map and team the Brief offered before the date."""
    results, maps = [], {}
    for name, rounds in reads.items():
        if rounds.empty:
            continue
        train, test = split(rounds, cut)
        test = test[test.circuit == league]
        if len(train) < MIN_TRAIN or test.empty:
            continue
        picks = forecast(train, test, list(SITES[name]), split(plants[name], cut)[0])
        picks["called"] &= np.array([(name, team) in offered for team in test.team])
        right = picks.assign(map=name, series=test.series, circuit=test.circuit, **{f: picks[f] == test.site for f in FORECASTS})
        maps[name] = score(right, right.series)
        results.append(right)
    if not results:
        return None
    every = pd.concat(results, ignore_index=True)
    return {
        "overall": score(every, every.series), "maps": maps,
        "generalOverLeague": over_usual(every),
        "tableOverLean": gain_interval(every, every.series, "table", "lean"),
        "tableOverGeneral": gain_interval(every, every.series, "table", "general"),
        "tableErrorOverGeneral": gain_interval(every, every.series, "table_error", "general_error"),
        "modelOverLean": gain_interval(every, every.series, "model", "lean"),
        "modelOverTable": gain_interval(every, every.series, "model", "table"),
    }


def main():
    parser = argparse.ArgumentParser(description="Can the first seconds of an attack name the site?")
    parser.add_argument("--at", type=int, default=READ_AT, help="seconds after the barriers drop")
    args = parser.parse_args()
    with connect() as con:
        result = run(con, args.at)
        if args.at == READ_AT:
            save(con, "sites", result)
    if not result["leagues"]:
        print(f"No map has {MIN_TRAIN} earlier planted rounds and at least one later one to test on.")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
