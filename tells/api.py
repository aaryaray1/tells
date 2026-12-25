from functools import lru_cache
from typing import Annotated, Literal

import duckdb
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles

from tells import answers, mirror, scout, sites
from tells.abilities import KINDS
from tells.config import ROOT
from tells.maps import describe_map
from tells.results import current
from tells.store import connect

app = FastAPI(title="Tells")
SITE = ROOT / "web" / "dist"
Side = Literal["attacker", "defender"]
League = Literal["VCT", "Game Changers"]


@lru_cache(maxsize=1)
def database():
    return connect()


def cursor():
    con = database().cursor()
    try:
        yield con
    finally:
        con.close()


@lru_cache(maxsize=1)
def all_options():
    with database().cursor() as con:
        return scout.options(con)


@lru_cache(maxsize=32)
def drawn_map(name):
    with database().cursor() as con:
        return describe_map(con, name)


@lru_cache(maxsize=16)
def early_reads(name):
    with database().cursor() as con:
        return sites.early_reads(con, name)


@lru_cache(maxsize=1)
def mirror_tables():
    with database().cursor() as con:
        try:
            return mirror.load(con)
        except duckdb.CatalogException as problem:
            raise HTTPException(503, "The match database is out of date. Run python -m tells.extract and python -m tells.store, then restart") from problem


@lru_cache(maxsize=1)
def first_smokes():
    with database().cursor() as con:
        return answers.load(con)


def known_map(name):
    if name not in {m["map"] for m in all_options()["maps"]}:
        raise HTTPException(404, "Unknown map")
    return name


def filters(team: str, map: str, side: Side | None = None, player: str | None = None,
            agent: str | None = None, patch: str | None = None, composition: str | None = None):
    return scout.Filters(team, known_map(map), side, player, agent, patch, composition)


Con = Annotated[object, Depends(cursor)]
Chosen = Annotated[scout.Filters, Depends(filters)]


@app.get("/api/options")
def get_options():
    return all_options()


@app.get("/api/maps/{name}")
def get_map(name: str):
    return drawn_map(known_map(name))


@app.get("/api/choices")
def get_choices(con: Con, chosen: Chosen):
    return scout.choices(con, chosen)


@app.get("/api/sample")
def get_sample(con: Con, chosen: Chosen):
    return {"sample": scout.sample(con, chosen)}


@app.get("/api/utility")
def get_utility(con: Con, chosen: Chosen, kind: Annotated[list[str], Query()] = ("placeable",),
                ability: str | None = None, least: Annotated[int, Query(ge=1, le=200)] = 10):
    if not set(kind) <= set(KINDS):
        raise HTTPException(422, "Unknown kind of utility")
    return scout.utility(con, chosen, tuple(kind), ability, least) | {"test": current(con, "habits")}


@app.get("/api/operator")
def get_operator(con: Con, chosen: Chosen, weapon: str = "Operator"):
    if weapon not in scout.WEAPONS:
        raise HTTPException(422, "Unknown weapon")
    return scout.operator(con, chosen, weapon)


@app.get("/api/sites")
def get_sites(con: Con, chosen: Chosen):
    if chosen.map not in sites.SITES:
        raise HTTPException(404, "This map's sites aren't labelled yet")
    return sites.site_reads(con, chosen, early_reads(chosen.map)) | {"test": current(con, "sites")}


@app.get("/api/mirror")
def get_mirror(con: Con, chosen: Chosen):
    return mirror.report(con, mirror_tables(), chosen) | {"test": current(con, "mirror")}


@app.get("/api/answers")
def get_answers(con: Con, chosen: Chosen, us: str):
    if chosen.map not in sites.SITES:
        raise HTTPException(404, "This map's sites aren't labelled yet")
    return answers.report(con, first_smokes(), chosen, us) | {"test": current(con, "answers")}


@app.get("/api/evidence")
def get_evidence(con: Con, chosen: Chosen, ability: str, cx: int, cy: int, league: League | None = None):
    return scout.evidence(con, chosen, ability, (cx, cy), league)


if SITE.exists():
    app.mount("/", StaticFiles(directory=SITE, html=True), name="site")
