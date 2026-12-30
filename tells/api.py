import logging
from functools import lru_cache, wraps
from threading import RLock
from typing import Annotated, Literal

import duckdb
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles

from tells import answers, brief, mirror, scout, sites
from tells.abilities import KINDS
from tells.config import ROOT
from tells.demo import is_made_up
from tells.maps import describe_map
from tells.results import FILES, current
from tells.store import connect

log = logging.getLogger("uvicorn.error")
app = FastAPI(title="Tells")
SITE = ROOT / "web" / "dist"
Side = Literal["attacker", "defender"]
League = Literal["VCT", "Game Changers"]


def shared(maxsize):
    """Caches results and makes a second caller wait for the first, instead of repeating heavy work beside it."""
    def wrap(load):
        cached, lock = lru_cache(maxsize)(load), RLock()

        @wraps(load)
        def once(*args):
            with lock:
                return cached(*args)
        once.cache_clear = cached.cache_clear
        return once
    return wrap


@app.middleware("http")
async def recheck_pages(request, call_next):
    """Makes browsers ask again for the page, since an old copy points at scripts that no longer exist."""
    reply = await call_next(request)
    if not request.url.path.startswith("/assets/"):
        reply.headers["Cache-Control"] = "no-cache"
    return reply


@shared(1)
def database():
    return connect()


def cursor():
    con = database().cursor()
    try:
        yield con
    finally:
        con.close()


@shared(1)
def all_options():
    with database().cursor() as con:
        return scout.options(con) | {"madeUp": is_made_up(con)}


@shared(32)
def drawn_map(name):
    with database().cursor() as con:
        return describe_map(con, name)


@shared(16)
def early_reads(name):
    with database().cursor() as con:
        return sites.early_reads(con, name)


@shared(1)
def mirror_tables():
    with database().cursor() as con:
        try:
            return mirror.load(con)
        except duckdb.CatalogException as problem:
            raise HTTPException(503, "The match database is out of date. Run python -m tells.extract and python -m tells.store, then restart") from problem


@shared(1)
def first_smokes():
    with database().cursor() as con:
        return answers.load(con)


def warm_up():
    """Fills the slow caches in the background, so the first visitor doesn't wait for them."""
    try:
        names = [m["map"] for m in all_options()["maps"]]
        mirror_tables()
        first_smokes()
        for name in names:
            drawn_map(name)
            if name in sites.SITES:
                early_reads(name)
        log.info("Every screen is ready")
    except (duckdb.Error, HTTPException, OSError) as problem:
        log.warning("Could not prepare the screens: %s", getattr(problem, "detail", problem))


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
    test = current(con, "habits")
    weights = (test or {}).get("weights")
    return scout.utility(con, chosen, tuple(kind), ability, least, weights=weights) | {"test": test}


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


@app.get("/api/brief")
def get_brief(con: Con, team: str, map: str, us: str):
    known_map(map)
    tests = {name: current(con, name) for name in FILES}
    early = early_reads(map) if map in sites.SITES else None
    return brief.report(con, scout.Filters(team, map), us, tests, early, first_smokes(), mirror_tables())


@app.get("/api/evidence")
def get_evidence(con: Con, chosen: Chosen, ability: str, cx: int, cy: int, league: League | None = None):
    return scout.evidence(con, chosen, ability, (cx, cy), league)


if SITE.exists():
    app.mount("/", StaticFiles(directory=SITE, html=True), name="site")
