import argparse
import json
from dataclasses import replace

import numpy as np
import pandas as pd

from tells.abilities import describe
from tells.backtest import SPANS, cutoffs, dates, open_maps
from tells.results import save
from tells.scout import leagues_played, sample
from tells.sites import SITES, label_sites, split
from tells.store import LEAGUE, connect

CELL = 1000
REACT_SECONDS = 8
EARLY_SECONDS = 20
MIN_PLANTS = 10
MIN_SHARE = 0.7
MIN_OWN_PLANTS = 5
MIN_SEEN = 3
MIN_RESPONSE = 10
MIN_GROUP_SERIES = 5
READY = (2, 3)
ROUND = ["series", "session", "game", "round"]
SPOT = ["league", "map", "ability", "cx", "cy"]
MOST_READS = 2
LETTERS = ("A", "B", "C")

FINITE = "select * from positions where isfinite(x::double) and isfinite(y::double)"

SMOKES = f"""
with spans as ({SPANS}),
firsts as (
    select c.series, c.session, c.game, c.round, c.t, c.ability, p.player, p.name, p.agent, p.patch, p.composition, p.map,
           p.team, p.x as start_x, p.y as start_y, r.defense, {LEAGUE.replace("event", "r.event")} as league,
           r.winner = r.defense as held, r.began, r.length, r.plant_t, r.plant_x, r.plant_y, series_began, series_ended
    from casts c
    join player_rounds p using (series, session, game, round, player)
    join round_info r using (series, session, game, round)
    join spans using (series)
    where c.kind = 'smoke' and c.t >= 0 and p.side = 'attacker'
    qualify row_number() over (partition by c.series, c.session, c.game, c.round order by c.t, c.player, c.ability) = 1)
select f.* exclude (start_x, start_y), if(q.t is null, f.start_x, q.x) as x, if(q.t is null, f.start_y, q.y) as y
from firsts f asof left join ({FINITE}) q
  on f.series = q.series and f.session = q.session and f.game = q.game and f.round = q.round
 and f.player = q.player and f.t >= q.t
where f.t < least(f.length, f.plant_t)
  and not exists (
    from kills k where k.series = f.series and k.session = f.session and k.game = f.game and k.round = f.round
      and k.victim = f.player and k.t < f.t and not exists (
        from revives v where v.series = k.series and v.session = k.session and v.game = k.game and v.round = k.round
          and v.player = k.victim and v.t between k.t and f.t))
order by all
"""
STANDING = f"""
with alive as (
    select s.series, s.session, s.game, s.round, p.player, p.side, max(q.t) as seen,
           arg_max(q.x, q.t) as x, arg_max(q.y, q.t) as y
    from smokes s join player_rounds p using (series, session, game, round)
    join ({FINITE}) q using (series, session, game, round, player)
    where q.t <= s.t + $wait group by all),
died as (select s.series, s.session, s.game, s.round, k.victim as player, max(k.t) as died
         from smokes s join kills k using (series, session, game, round) where k.t <= s.t + $wait group by all)
select alive.* exclude (seen) from alive left join died using (series, session, game, round, player)
where died is null or seen > died
"""
PLANTS = f"""
with spans as ({SPANS})
select {LEAGUE} as league, map, plant_x, plant_y, series_began, series_ended
from round_info join spans using (series) where plant_x is not null and plant_y is not null
"""


def load(con):
    """Returns every round's first attacking smoke, where the bomb went and where defenders stood around it."""
    smokes = con.execute(SMOKES).df()
    smokes = smokes[smokes["map"].isin(SITES) & paired(smokes, "x", "y")].reset_index(drop=True)
    smokes = smokes.assign(cx=(smokes.x // CELL).astype(int), cy=(smokes.y // CELL).astype(int),
                           site=nearest(smokes, "plant_x", "plant_y"))
    con.register("smokes", smokes[[*ROUND, "t"]])
    try:
        at_cast, after = (con.execute(STANDING, {"wait": wait}).df() for wait in (0, REACT_SECONDS))
    finally:
        con.unregister("smokes")
    for prefix, standing in (("before", at_cast), ("after", after)):
        standing = standing.merge(smokes[[*ROUND, "map"]], on=ROUND)
        standing["near"] = nearest(standing, "x", "y")
        smokes = smokes.merge(head_counts(standing, prefix), on=ROUND, how="left")
    still_open = smokes.t + REACT_SECONDS < smokes[["plant_t", "length"]].min(axis=1)
    full = smokes.pop("before_full").eq(True) & smokes.pop("after_full").eq(True)
    return smokes.assign(full=full & still_open)


def paired(rows, x, y):
    return np.isfinite(rows[[x, y]].astype(float)).all(axis=1)


def nearest(rows, x, y):
    out = pd.Series(None, index=rows.index, dtype=object)
    for name, group in rows[paired(rows, x, y)].groupby("map"):
        out.loc[group.index] = label_sites(group, SITES[name], x, y)
    return out


def head_counts(standing, prefix):
    defenders = standing[standing.side == "defender"]
    counts = {f"{prefix}_{s}": (defenders.near == s).groupby([defenders[c] for c in ROUND]).sum() for s in LETTERS}
    alive = standing.groupby([*ROUND, "side"]).size().unstack(fill_value=0).reindex(columns=["attacker", "defender"], fill_value=0)
    full = (alive.attacker == 5) & (alive.defender == 5)
    return pd.DataFrame(counts).reindex(full.index).assign(**{f"{prefix}_full": full}).reset_index()


def calls(smokes):
    """Finds smoke spots that were followed by one site in most earlier plants."""
    each = smokes[smokes.site.notna()].groupby([*SPOT, "site"]).size().rename("right").reset_index()
    each["known"] = each.groupby(SPOT).right.transform("sum")
    best = each.sort_values(["right", "site"], ascending=[False, True]).drop_duplicates(SPOT)
    best = best[(best.known >= MIN_PLANTS) & (best.right / best.known >= MIN_SHARE)]
    return best.rename(columns={"site": "call"})[[*SPOT, "call"]]


def called(smokes, table):
    """Adds the call to each round it covers, and how many defenders were at that site."""
    out = smokes.merge(table, on=SPOT)
    for name, prefix in (("before", "before"), ("there", "after")):
        out[name] = np.select([out.call == s for s in LETTERS], [out[f"{prefix}_{s}"] for s in LETTERS], np.nan).astype(float)
    return out


def goes_elsewhere(rows):
    """Tells whether this team's own plants after a called smoke mostly went to other sites."""
    known = rows[rows.site.notna()]
    return len(known) >= MIN_OWN_PLANTS and float((known.site == known.call).mean()) < 0.5


def trusted(rows):
    """Lists the team and spot pairs a coach would have been shown as a call."""
    known = rows.site.notna()
    each = rows.assign(known=known, right=known & (rows.site == rows.call)).groupby([*SPOT, "team"], as_index=False).agg(
        rounds=("call", "size"), known=("known", "sum"), right=("right", "sum"))
    elsewhere = (each.known >= MIN_OWN_PLANTS) & (each.right < 0.5 * each.known)
    return each.loc[(each.rounds >= MIN_SEEN) & ~elsewhere, [*SPOT, "team"]].assign(trusted=True)


def printed(rows):
    """Lists the few spots per team and map that the Brief would have shown."""
    seen = rows.groupby([*SPOT, "team"]).size().rename("seen").reset_index().merge(trusted(rows), on=[*SPOT, "team"])
    order = seen.sort_values(["seen", *SPOT], ascending=[False, *[True] * len(SPOT)])
    return order.groupby(["team", "league", "map"]).head(MOST_READS)[[*SPOT, "team"]]


def brief_score(known):
    """Scores the Brief's own reads, with the plants behind them on each map."""
    if known.series.nunique() < 2:
        return None
    better = (known.site == known.call).astype(float) - (known.site == known.usual).astype(float)
    return {**accuracy(known), **gap(better, known.series), "maps": {m: len(g) for m, g in known.groupby("map")}}


def counts(rows):
    return {"rounds": len(rows), "maps": int(rows.drop_duplicates(ROUND[:3]).shape[0]), "series": int(rows.series.nunique())}


def plants(rows):
    known = rows[rows.site.notna()]
    return {**counts(rows), "planted": int(rows.plant_t.notna().sum()), "known": len(known),
            "right": int((known.site == known.call).sum())}


def won(rows):
    return {**counts(rows), "held": int(rows.held.sum())}


def readiness(rows):
    """Splits full five against five rounds by how many defenders were at the called site."""
    full = rows[rows.full & rows.there.notna()]
    low, high = READY
    return {"few": won(full[full.there < low]), "ready": won(full[full.there.between(low, high)]), "many": won(full[full.there > high])}


def movement(rows):
    """Takes rounds that began too thin at the called site and splits them by whether 2 or 3 were there soon after."""
    full = rows[rows.full & rows.there.notna()]
    thin = full[full.before < READY[0]]
    return {"joined": won(thin[thin.there.between(*READY)]), "stayed": won(thin[thin.there < READY[0]])}


def joined_gap(rows):
    full = rows[rows.full & rows.there.notna()]
    thin = full[(full.before < READY[0]) & (full.there <= READY[1])]
    return within_maps(thin, thin.there >= READY[0])


def ready_gap(rows):
    full = rows[rows.full & rows.there.notna()]
    return within_maps(full, full.there.between(*READY))


def within_maps(rows, chosen, draws=20000, seed=0):
    """Averages the win rate difference over the maps that have both groups, if each group has enough separate series."""
    both = chosen.groupby([rows.league, rows["map"]]).transform("nunique") == 2
    rows, chosen = rows[both], chosen[both]
    used = {"chosen": counts(rows[chosen]), "rest": counts(rows[~chosen])}
    if min(group["series"] for group in used.values()) < MIN_GROUP_SERIES:
        return None
    series, _ = pd.factorize(rows.series)
    place = rows.groupby(["league", "map"]).ngroup().to_numpy()
    table = np.zeros((series.max() + 1, place.max() + 1, 4))
    column = np.where(chosen, 0, 2)
    np.add.at(table, (series, place, column), rows.held.to_numpy(float))
    np.add.at(table, (series, place, column + 1), 1)
    weights = np.random.default_rng(seed).multinomial(len(table), np.full(len(table), 1 / len(table)), size=draws)
    point = difference(table.sum(axis=0)[None])[0]
    drawn = difference(np.tensordot(weights, table, axes=1))
    low, high = np.percentile(drawn[np.isfinite(drawn)], [2.5, 97.5])
    return {"gain": float(point), "low": float(low), "high": float(high), **used}


def difference(tables):
    a, na, b, nb = np.moveaxis(tables, -1, 0)
    both = (na > 0) & (nb > 0)
    weight = np.divide(na * nb, na + nb, out=np.zeros_like(na), where=both)
    gap = np.divide(a, na, out=np.zeros_like(a), where=both) - np.divide(b, nb, out=np.zeros_like(b), where=both)
    total = weight.sum(axis=1)
    return np.divide((gap * weight).sum(axis=1), total, out=np.full(len(total), np.nan), where=total > 0)


def backed(rows):
    """Tells whether this one spot has enough rounds to say 2 or 3 defenders did better."""
    split_up = readiness(rows)
    rest = split_up["few"]["rounds"] + split_up["many"]["rounds"]
    gap = ready_gap(rows) if min(split_up["ready"]["rounds"], rest) >= MIN_RESPONSE else None
    return bool(gap and gap["low"] > 0)


def report(con, smokes, filters, us, size=250):
    attack = replace(filters, side="attacker")
    every = called(smokes, calls(smokes))
    keep = (smokes.team == filters.team) & (smokes["map"] == filters.map)
    for column in ("player", "agent", "patch", "composition"):
        value = getattr(attack, column)
        if value is not None:
            keep &= smokes[column] == value
    here = smokes[keep]
    out = []
    for key, rows in every.merge(here[ROUND], on=ROUND).groupby(SPOT):
        if len(rows) < MIN_SEEN:
            continue
        same = every[(every[SPOT] == list(key)).all(axis=1)]
        planted = rows[rows.plant_t.notna()]
        out.append({
            "ability": describe(key[2]).name, "agent": rows.agent.mode().iloc[0], "league": key[0], "cell": [int(key[3]), int(key[4])],
            "x": round(rows.x.mean()), "y": round(rows.y.mean()), "time": float(rows.t.median()), "call": rows.call.iloc[0],
            "breaks": goes_elsewhere(rows), "basis": plants(same), "theirs": plants(rows), "others": plants(same[same.team != filters.team]),
            "warning": float((planted.plant_t - planted.t).median()) if len(planted) else None,
            "spot": readiness(same[same.defense != us]), "backed": backed(same[same.defense != us]),
            "ours": readiness(same[same.defense == us]), "evidence": evidence(con, rows),
        })
    out.sort(key=lambda a: (a["breaks"], -a["theirs"]["rounds"]))
    leagues = leagues_played(con, attack)
    shown = every.merge(trusted(every), on=[*SPOT, "team"])
    theirs = shown[shown.league.isin(leagues) & (shown.defense != us)]
    ours = shown[(shown.defense == us) & (shown["map"] == filters.map)]
    heat = here.assign(hx=(here.x // size).astype(int), hy=(here.y // size).astype(int)).groupby(["hx", "hy"]).size()
    return {
        "sample": sample(con, attack), "smoked": counts(here), "answers": out, "centres": SITES[filters.map], "leagues": leagues,
        "league": readiness(theirs), "moved": movement(theirs), "ours": readiness(ours),
        "heat": [{"cx": int(x), "cy": int(y), "rounds": int(n)} for (x, y), n in heat.items()], "heatSize": size,
        "reactSeconds": REACT_SECONDS, "minPlants": MIN_PLANTS, "minShare": MIN_SHARE,
    }


def evidence(con, rows):
    names = dict(con.execute("select team, any_value(name) from teams group by team").fetchall())
    return [{"series": r.series, "session": int(r.session), "game": str(r.game), "round": int(r.round), "date": str(r.began.date()),
             "opponent": names.get(r.defense), "name": r.name_, "time": round(r.t, 1), "site": r.site if isinstance(r.site, str) else None,
             "plant": round(r.plant_t, 1) if pd.notna(r.plant_t) else None, "held": bool(r.held)}
            for r in rows.rename(columns={"name": "name_"}).sort_values(["began", "round"], ascending=False).itertuples()]


def gap(values, series, draws=1000, seed=0):
    """Gives a mean with an interval from resampling whole series."""
    each = pd.Series(np.asarray(values, float)).groupby(np.asarray(series)).agg(["sum", "size"])
    picks = np.random.default_rng(seed).integers(0, len(each), (draws, len(each)))
    total, size = each["sum"].to_numpy(), each["size"].to_numpy()
    low, high = np.percentile(total[picks].sum(axis=1) / size[picks].sum(axis=1), [2.5, 97.5])
    return {"gain": float(total.sum() / size.sum()), "low": float(low), "high": float(high)}


def usual_sites(con, cut):
    """Names each map's most planted site in every earlier match, with or without a smoke."""
    every = con.execute(PLANTS).df()
    every = every[every["map"].isin(SITES)].reset_index(drop=True)
    every = every.assign(site=nearest(every, "plant_x", "plant_y"))
    earlier, _ = split(every[every.site.notna()], cut)
    return earlier.groupby(["league", "map"]).site.agg(lambda s: s.mode().iloc[0]).rename("usual")


def accuracy(rows):
    return {"known": len(rows), "series": int(rows.series.nunique()), "right": int((rows.site == rows.call).sum()),
            "usual": int((rows.site == rows.usual).sum())}


def run(con, smokes, cuts):
    """Shows a coach only what earlier matches gave, then scores those calls on later matches, per league."""
    out = {}
    for league, cut in cuts.items():
        train, test = split(smokes[(smokes.league == league) & smokes["map"].isin(open_maps(con, cut))], cut)
        earlier = called(train, calls(train))
        table = earlier[[*SPOT, "call"]].drop_duplicates()
        rows = called(test, table).merge(trusted(earlier), on=[*SPOT, "team"]).join(usual_sites(con, cut), on=["league", "map"])
        known = rows[rows.site.notna()]
        if known.series.nunique() < 2:
            continue
        better = (known.site == known.call).astype(float) - (known.site == known.usual).astype(float)
        out[league] = {
            **plants(rows), "all": accuracy(known), "early": accuracy(known[known.plant_t - known.t >= EARLY_SECONDS]),
            "overUsual": gap(better, known.series), "readiness": readiness(rows), "readyGap": ready_gap(rows),
            "moved": movement(rows), "movedGap": joined_gap(rows), "brief": brief_score(known.merge(printed(earlier), on=[*SPOT, "team"])),
        }
    return {"cutoffs": dates(cuts), "leagues": out}


def main():
    argparse.ArgumentParser(description="Does the first smoke name the site, and does reacting pay?").parse_args()
    with connect() as con:
        result = run(con, load(con), cutoffs(con))
        save(con, "answers", result)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
