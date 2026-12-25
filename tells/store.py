import duckdb
import pandas as pd

from tells.abilities import CATALOGUE
from tells.config import CACHE_DIR, DATA_DIR

DB_PATH = CACHE_DIR / "tells.duckdb"
SOURCE_TABLES = ("games", "rounds", "players", "positions", "kills", "casts")

SCHEMA = """
create table matches as
select g.series, g.session, g.game, g.map, g.patch, g.min_x, g.min_y, g.max_x, g.max_y,
       min(try_cast(m.started_at as timestamptz)) as began, any_value(s.event) as event
from raw_games g
join meta_games m on m.series_id = g.series and m.game_id = g.game and m.session = g.session::varchar
join meta_series s on s.series_id = g.series
where g.valid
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
from raw_positions p join round_info using (series, session, game, round);

create table kills as
select k.* exclude (valid) from raw_kills k join round_info using (series, session, game, round);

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


def build(con, tables_dir, data_dir):
    for name in SOURCE_TABLES:
        files = quoted(tables_dir / name / "*.parquet")
        con.execute(f"create view raw_{name} as select * from read_parquet({files}, union_by_name=true)")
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


def main():
    fresh = DB_PATH.with_suffix(".new")
    fresh.unlink(missing_ok=True)
    with duckdb.connect(str(fresh)) as con:
        build(con, CACHE_DIR / "tables", DATA_DIR)
        for name in ("matches", "round_info", "player_rounds", "casts", "positions", "kills", "charges"):
            print(name, con.execute(f"select count(*) from {name}").fetchall()[0][0])
    fresh.replace(DB_PATH)


if __name__ == "__main__":
    main()
