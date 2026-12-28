import hashlib
import json

import duckdb
import pandas as pd

from tells.abilities import CATALOGUE
from tells.config import CACHE_DIR, DATA_DIR, ROOT
from tells.extract import fingerprint, finished, series_jobs
from tells.lock import alone
from tells.manifest import inside

DB_PATH = CACHE_DIR / "tells.duckdb"
SOURCE_TABLES = ("games", "rounds", "players", "positions", "kills", "casts")
BUILT_BY = ("store.py", "abilities.py")
FORMAT = 3
METADATA = ("meta/games.csv", "meta/teams.csv", "meta/characters.csv", "val/series.csv")
LEAGUE = "case when event like 'Game Changers%' then 'Game Changers' else 'VCT' end"

SCHEMA = """
create table matches as
select g.series, g.session, g.game, g.map, g.patch, g.min_x, g.min_y, g.max_x, g.max_y,
       min(try_cast(m.started_at as timestamptz)) as began, any_value(s.event) as event
from raw_games g
join meta_games m on m.series_id = g.series and m.game_id = g.game and m.session = g.session::varchar
join meta_series s on s.series_id = g.series
where g.valid and lower(m.session_valid) = 'true'
group by all;

create table round_info as
select r.series, r.session, r.game, r.round, m.map, m.patch, m.began, m.event, r.attack, r.defense,
       r.winner, r.win_type, r.length, r.plant_t, r.plant_x, r.plant_y
from raw_rounds r join matches m using (series, session, game);

create table player_rounds as
select p.series, p.session, p.game, p.round, p.player, p.name, p.team, p.side, coalesce(c.name, p.agent) as agent,
       p.weapon, p.armor, p.loadout, p.x, p.y, i.map, i.patch, i.began, i.event,
       case when p.team = i.attack then i.defense else i.attack end as opponent,
       p.team = i.winner as won,
       string_agg(coalesce(c.name, p.agent, 'unknown'), ', ') over lineup as composition
from raw_players p
join round_info i using (series, session, game, round)
left join meta_characters c on c.character_id = p.agent
window lineup as (partition by p.series, p.session, p.game, p.round, p.team order by coalesce(c.name, p.agent)
                  rows between unbounded preceding and unbounded following);

create table casts as
select c.series, c.session, c.game, c.round, c.player, c.ability, a.kind, c.t, c.x, c.y, c.vx, c.vy
from raw_casts c
join round_info using (series, session, game, round)
left join abilities a using (ability);

create table positions as
select p.series, p.session, p.game, p.round, p.player, p.t, p.x, p.y
from raw_positions p join round_info using (series, session, game, round)
-- Two updates can share a timestamp, so keep the one the feed wrote last
qualify row_number() over (partition by p.series, p.session, p.game, p.round, p.player, p.t order by p.file_row_number desc) = 1;

create table kills as
select k.* exclude (valid) from raw_kills k join round_info using (series, session, game, round);

create table revives as
select v.series, v.session, v.game, v.round, v.player, v.t
from raw_revives v join round_info using (series, session, game, round);

create table charges as
select p.series, p.session, p.game, p.round, p.player,
       unnest(regexp_extract_all(p.charges, $$["']([^"{}:,]+)["']: \\d+$$, 1)) as ability,
       unnest(regexp_extract_all(p.charges, $$["'][^"{}:,]+["']: (\\d+)$$, 1))::int as held
from raw_players p join round_info using (series, session, game, round);

create table teams as select team_id as team, name from meta_teams;
"""


def quoted(path):
    return "'" + path.as_posix().replace("'", "''") + "'"


def connect(read_only=True):
    return duckdb.connect(str(DB_PATH), read_only=read_only)


def lists(data_dir):
    """Sums up each match list that is present, so a later correction to one shows."""
    found = {name: inside(name, data_dir) for name in METADATA}
    return {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in found.items() if path.exists()}


def generation(tables_dir, data_dir):
    """Changes whenever the extracted matches or the code that builds the tables change."""
    digest = hashlib.sha256()
    for name in BUILT_BY:
        digest.update((ROOT / "tells" / name).read_bytes())
    for name in METADATA:
        digest.update(inside(name, data_dir).read_bytes())
    for done in sorted(tables_dir.glob("*.done")):
        digest.update(f"{done.stem}:{done.read_text()}".encode())
    return digest.hexdigest()


def require_complete(tables_dir):
    """Refuses tables from a series that never finished or whose files changed since, and returns what each was made from."""
    found = {path.stem for pattern in ("*.done", "*/*.parquet") for path in tables_dir.glob(pattern)}
    made_from = {series: finished(tables_dir, series) for series in found}
    broken = [series for series, inputs in made_from.items() if inputs is None]
    if broken or not found:
        raise RuntimeError(f"Extraction is not finished for {len(broken) or 'any'} series. Run python -m tells.extract")
    return made_from


def require_current(made_from):
    """Refuses a set of series that is missing matches or was made by other code or files."""
    old = [series for series, *inputs in series_jobs() if made_from.get(series) != fingerprint(series, *inputs)]
    if old:
        raise RuntimeError(f"{len(old)} series need extracting again. Run python -m tells.extract")


def build(con, tables_dir, data_dir):
    require_complete(tables_dir)
    before, listed = generation(tables_dir, data_dir), json.dumps(lists(data_dir))
    for name in SOURCE_TABLES:
        files = quoted(tables_dir / name / "*.parquet")
        numbered = ", file_row_number=true" if name == "positions" else ""
        con.execute(f"create view raw_{name} as select * from read_parquet({files}, union_by_name=true{numbered})")
    if any((tables_dir / "revives").glob("*.parquet")):
        files = quoted(tables_dir / "revives" / "*.parquet")
        con.execute(f"create view raw_revives as select * from read_parquet({files}, union_by_name=true)")
    else:
        con.execute("create view raw_revives as select *, null::varchar as player, null::double as t from raw_rounds where false")
    for name in ("games", "teams", "characters"):
        source = quoted(data_dir / "meta" / f"{name}.csv")
        con.execute(f"create view meta_{name} as select * from read_csv({source}, all_varchar=true)"
                    " where title = 'val'")
    index = quoted(data_dir / "val" / "series.csv")
    con.execute(f"create view meta_series as select * from read_csv({index}, all_varchar=true)")
    kinds = pd.DataFrame([(key, a.kind) for key, a in CATALOGUE.items()], columns=["ability", "kind"])
    con.register("abilities", kinds)
    con.execute(SCHEMA)
    con.unregister("abilities")
    con.execute("create table build_info as select ? as generation, ? as format, ? as lists", [before, FORMAT, listed])
    if generation(tables_dir, data_dir) != before:
        raise RuntimeError("The extracted matches changed during the build. Run it again")


def main():
    with alone("writer"):
        publish()


def publish():
    require_current(require_complete(CACHE_DIR / "tables"))
    fresh = DB_PATH.with_suffix(".new")
    fresh.unlink(missing_ok=True)
    with duckdb.connect(str(fresh)) as con:
        build(con, CACHE_DIR / "tables", DATA_DIR)
        for name in ("matches", "round_info", "player_rounds", "casts", "positions", "kills", "revives", "charges"):
            print(name, con.execute(f"select count(*) from {name}").fetchall()[0][0])
    fresh.replace(DB_PATH)


if __name__ == "__main__":
    main()
