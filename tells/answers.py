import argparse
import json
from dataclasses import replace

import numpy as np
import pandas as pd

from tells.abilities import describe
from tells.backtest import cutoff
from tells.results import save
from tells.scout import COLUMNS, sample
from tells.sites import SITES, label_sites, split
from tells.store import LEAGUE, connect

CELL = 1000
PLANT_GAP = 5
REACT_SECONDS = 8
MIN_PLANTS = 10
MIN_SHARE = 0.7
MIN_OWN_PLANTS = 5
MIN_SEEN = 3
READY = (2, 3)
ROUND = ["series", "session", "game", "round"]
SPOT = ["league", "map", "ability", "cx", "cy"]
LETTERS = ("A", "B", "C")

SMOKES = f"""
with spans as (select series, min(began) as series_began, max(began) as series_ended from round_info group by series)
select c.series, c.session, c.game, c.round, c.t, c.ability, c.x, c.y, floor(c.x / $cell)::int as cx,
       floor(c.y / $cell)::int as cy, p.player, p.name, p.agent, p.patch, p.composition, p.map, p.team, p.side,
       r.defense, {LEAGUE.replace("event", "r.event")} as league, r.winner = r.defense as held, r.began,
       r.plant_t, r.plant_x, r.plant_y, series_began, series_ended
from casts c
join player_rounds p using (series, session, game, round, player)
join round_info r using (series, session, game, round)
join spans using (series)
where c.kind = 'smoke' and c.t >= 0 and p.side = 'attacker'
qualify row_number() over (partition by c.series, c.session, c.game, c.round order by c.t, c.player, c.ability, c.x, c.y) = 1
"""
STANDING = """
with alive as (
    select s.series, s.session, s.game, s.round, p.player, p.side, max(q.t) as seen,
           arg_max(q.x, q.t) as x, arg_max(q.y, q.t) as y
    from smokes s join player_rounds p using (series, session, game, round)
    join positions q using (series, session, game, round, player)
    where q.t <= s.t + $wait group by all),
died as (select s.series, s.session, s.game, s.round, k.victim as player, max(k.t) as died
         from smokes s join kills k using (series, session, game, round) where k.t <= s.t + $wait group by all)
select alive.* exclude (seen) from alive left join died using (series, session, game, round, player)
where died is null or seen > died
"""


def load(con):
    """Returns every round's first attacking smoke, where the bomb went and where defenders stood soon after."""
    smokes = con.execute(SMOKES, {"cell": CELL}).df()
    smokes = smokes[smokes["map"].isin(SITES) & smokes.x.notna()].reset_index(drop=True)
    smokes = smokes[smokes.plant_t.isna() | (smokes.t <= smokes.plant_t - PLANT_GAP)].reset_index(drop=True)
    smokes["site"] = nearest(smokes, "plant_x", "plant_y")
    con.register("smokes", smokes[[*ROUND, "t"]])
    try:
        standing = con.execute(STANDING, {"wait": REACT_SECONDS}).df()
    finally:
        con.unregister("smokes")
    standing = standing.merge(smokes[[*ROUND, "map"]], on=ROUND)
    standing["near"] = nearest(standing, "x", "y")
    return smokes.merge(head_counts(standing), on=ROUND, how="left")


def nearest(rows, x, y):
    out = pd.Series(None, index=rows.index, dtype=object)
    for name, group in rows[rows[x].notna()].groupby("map"):
        out.loc[group.index] = label_sites(group, SITES[name], x, y)
    return out


def head_counts(standing):
    defenders = standing[standing.side == "defender"]
    counts = {f"at_{s}": (defenders.near == s).groupby([defenders[c] for c in ROUND]).sum() for s in LETTERS}
    alive = standing.groupby([*ROUND, "side"]).size().unstack(fill_value=0).reindex(columns=["attacker", "defender"], fill_value=0)
    full = (alive.attacker == 5) & (alive.defender == 5)
    return pd.DataFrame(counts).reindex(full.index).assign(full=full).reset_index()


def calls(smokes):
    """Finds smoke spots that were followed by one site in most earlier plants."""
    planted = smokes[smokes.site.notna()]
    each = planted.groupby([*SPOT, "site"]).size().rename("right").reset_index()
    each["planted"] = each.groupby(SPOT).right.transform("sum")
    best = each.sort_values(["right", "site"], ascending=[False, True]).drop_duplicates(SPOT)
    best = best[(best.planted >= MIN_PLANTS) & (best.right / best.planted >= MIN_SHARE)]
    return best.rename(columns={"site": "call"})[[*SPOT, "call"]]


def breakers(smokes, table):
    """Finds teams whose own plants after a called smoke mostly went elsewhere."""
    own = smokes[smokes.site.notna()].merge(table, on=SPOT)
    own = own.assign(right=own.site == own.call).groupby([*SPOT, "team"]).right.agg(["mean", "size"]).reset_index()
    return own[(own["size"] >= MIN_OWN_PLANTS) & (own["mean"] < 0.5)][[*SPOT, "team"]].assign(breaks=True)


def called(smokes, table, against=None):
    """Adds the call to each round it covers, and how many defenders were at that site."""
    out = smokes.merge(table, on=SPOT)
    out = out.merge(breakers(smokes, table) if against is None else against, on=[*SPOT, "team"], how="left")
    out["breaks"] = out.breaks.eq(True)
    there = np.select([out.call == s for s in LETTERS], [out[f"at_{s}"] for s in LETTERS], np.nan).astype(float)
    return out.assign(there=there, full=out.full.eq(True))


def counts(rows):
    return {"rounds": len(rows), "maps": int(rows.drop_duplicates(ROUND[:3]).shape[0]), "series": int(rows.series.nunique())}


def plants(rows):
    known = rows[rows.site.notna()]
    return {**counts(rows), "planted": len(known), "right": int((known.site == known.call).sum())}


def readiness(rows):
    """Splits full five against five rounds by how many defenders were at the called site."""
    full = rows[rows.full & rows.there.notna()]
    low, high = READY
    groups = {"few": full.there < low, "ready": full.there.between(low, high), "many": full.there > high}
    return {name: {**counts(full[mask]), "held": int(full[mask].held.sum())} for name, mask in groups.items()}


def report(con, smokes, filters, us, size=250):
    attack = replace(filters, side="attacker")
    table = calls(smokes)
    every = called(smokes, table)
    keep = smokes.team == filters.team
    for column in COLUMNS:
        value = getattr(attack, column)
        if column != "team" and value is not None:
            keep &= smokes[column] == value
    mine = every.merge(smokes.loc[keep, ROUND], on=ROUND)
    out = []
    for key, rows in mine.groupby(SPOT):
        if len(rows) < MIN_SEEN:
            continue
        same = every[(every[SPOT] == list(key)).all(axis=1)]
        planted = rows[rows.site.notna()]
        out.append({
            "ability": describe(key[2]).name, "agent": rows.agent.mode().iloc[0], "league": key[0], "cell": [int(key[3]), int(key[4])],
            "x": round(rows.x.mean()), "y": round(rows.y.mean()), "time": float(rows.t.median()), "call": rows.call.iloc[0],
            "breaks": bool(rows.breaks.any()), "theirs": plants(rows), "others": plants(same[same.team != filters.team]),
            "warning": float((planted.plant_t - planted.t).median()) if len(planted) else None,
            "ours": readiness(same[same.defense == us]), "evidence": evidence(con, rows),
        })
    out.sort(key=lambda a: (a["breaks"], -a["theirs"]["rounds"]))
    here = smokes[keep & (smokes["map"] == filters.map)]
    leagues = sorted(here.league.unique())
    shown = every[every.league.isin(leagues) & ~every.breaks]
    heat = here.assign(hx=(here.x // size).astype(int), hy=(here.y // size).astype(int)).groupby(["hx", "hy"]).size()
    return {
        "sample": sample(con, attack), "smoked": counts(here), "answers": out, "centres": SITES[filters.map],
        "leagues": leagues, "league": readiness(shown[shown.defense != us]),
        "ours": readiness(every[(every.defense == us) & (every["map"] == filters.map) & ~every.breaks]),
        "heat": [{"cx": int(x), "cy": int(y), "rounds": int(n)} for (x, y), n in heat.items()], "heatSize": size,
        "reactSeconds": REACT_SECONDS, "ready": list(READY), "minPlants": MIN_PLANTS, "minShare": MIN_SHARE,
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


def ready_gap(rows, draws=1000, seed=0):
    """Compares rounds with enough defenders against the rest, after removing each map's own average."""
    full = rows[rows.full & rows.there.notna()]
    ready = full.there.between(*READY)
    held = full.held.astype(float)
    above = held - held.groupby([full.league, full["map"]]).transform("mean")
    parts = pd.DataFrame({"series": full.series, "a": above.where(ready, 0), "na": ready, "b": above.where(~ready, 0), "nb": ~ready})
    parts = parts.groupby("series").sum()
    if len(parts) < 2 or not parts.na.sum() or not parts.nb.sum():
        return None
    values = parts.to_numpy(float)
    drawn = values[np.random.default_rng(seed).integers(0, len(values), (draws, len(values)))].sum(axis=1)
    drawn = drawn[(drawn[:, 1] > 0) & (drawn[:, 3] > 0)]
    low, high = np.percentile(drawn[:, 0] / drawn[:, 1] - drawn[:, 2] / drawn[:, 3], [2.5, 97.5])
    a, na, b, nb = values.sum(axis=0)
    return {"gain": float(a / na - b / nb), "low": float(low), "high": float(high)}


def run(smokes, cut):
    """Makes the calls from earlier matches only, then scores them on later ones, per league."""
    train, test = split(smokes, cut)
    table = calls(train)
    later = called(test, table, breakers(train, table))
    later = later[~later.breaks]
    known = train[train.site.notna()]
    usual = known.groupby(["league", "map"]).site.agg(lambda s: s.mode().iloc[0]).rename("usual")
    out = {}
    for league, rows in later.join(usual, on=["league", "map"]).groupby("league"):
        planted = rows[rows.site.notna()]
        if planted.series.nunique() < 2:
            continue
        right, usually = planted.site == planted.call, planted.site == planted.usual
        warning = planted.plant_t - planted.t
        early = warning >= 20
        out[league] = {
            **plants(rows), "usual": int(usually.sum()), "plantedSeries": int(planted.series.nunique()),
            "overUsual": gap(right.astype(float) - usually.astype(float), planted.series),
            "warning": float(warning.median()), 
            "early": {"planted": int(early.sum()), "right": int(right[early].sum()), "usual": int(usually[early].sum())},
            "readiness": readiness(rows), "readyGap": ready_gap(rows),
        }
    return {"cutoff": str(cut.date()), "leagues": out}


def main():
    argparse.ArgumentParser(description="Does the first smoke name the site, and does reacting pay?").parse_args()
    with connect() as con:
        result = run(load(con), cutoff(con))
        save(con, "answers", result)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
