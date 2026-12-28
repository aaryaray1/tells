import csv
import json
from datetime import UTC, datetime

import duckdb
import pandas as pd
import pytest

from tells.extract import finish
from tells.store import build, generation, lists


@pytest.fixture(scope="module")
def inputs(tmp_path_factory):
    def create(root, missing_agent=False):
        tables = root / "tables"
        data = root / "data"
        rows = {name: [] for name in ("games", "rounds", "players", "casts", "positions", "kills", "revives")}
        characters = [
            ("agent-a1", "Maple"), ("agent-a2", "Birch"), ("agent-a3", "Cedar"),
            ("agent-a4", "Aspen"), ("agent-a5", "Elm"), ("agent-b1", "Pine"),
            ("agent-b2", "Oak"), ("agent-b3", "Fir"), ("agent-b4", "Ash"), ("agent-b5", "Yew"),
        ]
        for session in (1, 2, 3):
            key = {"series": "series-1", "session": session, "game": "game-1"}
            valid = session != 3
            rows["games"].append({**key, "valid": valid, "map": "maple-map", "patch": "1.0",
                                  "min_x": 0, "min_y": 0, "max_x": 100, "max_y": 100})
            for number in (1, 2):
                round_key = {**key, "round": number}
                attack, defense = ("team-a", "team-b") if number == 1 else ("team-b", "team-a")
                rows["rounds"].append({**round_key, "attack": attack, "defense": defense,
                                       "winner": attack if session == 1 else defense,
                                       "win_type": "elimination", "length": 60.0,
                                       "plant_t": 30.0, "plant_x": 10.0, "plant_y": 20.0})
                for i, (agent, _) in enumerate(characters):
                    team = "team-a" if i < 5 else "team-b"
                    player = f"player-{i}"
                    rows["players"].append({**round_key, "player": player, "name": f"Name {i}",
                                            "team": team, "side": "attack" if team == attack else "defense",
                                            "agent": agent, "weapon": "rifle", "armor": 50,
                                            "loadout": 4000, "x": i, "y": i + 1,
                                            "charges": str({"trapwire": 2, "viper's-pit": 0})})
                    rows["positions"] += [{**round_key, "player": player, "t": 2.0, "x": x, "y": x + 1} for x in (99, i)]
                for ability in ("trapwire", "future-ability"):
                    rows["casts"].append({**round_key, "player": "player-0", "ability": ability,
                                          "t": 5.0, "x": 1, "y": 2, "vx": 3, "vy": 4})
                rows["kills"].append({**round_key, "valid": valid, "killer": "player-0", "victim": "player-5"})
                rows["revives"].append({**round_key, "valid": valid, "player": "player-5", "t": 40.0})

        tables.mkdir()
        with duckdb.connect() as con:
            for name, records in rows.items():
                folder = tables / name
                folder.mkdir(parents=True)
                con.register("synthetic_rows", pd.DataFrame(records))
                con.execute("copy synthetic_rows to ? (format parquet)", [str(folder / "part.parquet")])
                con.unregister("synthetic_rows")
        finish(tables, "part", "made up")

        csv_files = {
            data / "meta" / "games.csv": [
                {"title": "val", "series_id": "series-1", "game_id": "game-1", "session": str(session),
                 "started_at": f"2026-01-0{session}T00:00:00Z", "session_valid": "True"}
                for session in (1, 2, 3)
            ],
            data / "meta" / "teams.csv": [
                {"title": "val", "team_id": "team-a", "name": "Team A"},
                {"title": "val", "team_id": "team-b", "name": "Team B"},
            ],
            data / "meta" / "characters.csv": [
                {"title": "val", "character_id": agent, "name": name} for agent, name in characters
                if not missing_agent or agent != "agent-a1"
            ],
            data / "val" / "series.csv": [{"series_id": "series-1", "event": "Synthetic event"}],
        }
        for path, records in csv_files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("w", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, fieldnames=records[0].keys())
                writer.writeheader()
                writer.writerows(records)
        return tables, data

    return lambda missing_agent=False: create(tmp_path_factory.mktemp("store"), missing_agent)


@pytest.fixture(scope="module")
def store(inputs):
    tables, data = inputs()
    with duckdb.connect() as con:
        build(con, tables, data)
        yield con


def test_invalid_sessions_are_excluded_from_all_match_tables(store):
    expected = {"matches": 1, "round_info": 2, "player_rounds": 20,
                "casts": 4, "positions": 20, "kills": 2}
    for table, count in expected.items():
        assert store.execute(f"select session, count(*) from {table} group by session order by session").fetchall() == [
            (1, count), (2, count),
        ]


def test_the_last_of_two_positions_at_one_moment_is_kept(store):
    assert store.execute("select distinct x from positions order by x").fetchall() == [(i,) for i in range(10)]


def test_charges_are_read_per_ability_even_with_an_apostrophe(store):
    assert store.execute("select ability, held, count(*) from charges group by all order by ability").fetchall() == [
        ("trapwire", 2, 40), ("viper's-pit", 0, 40),
    ]


def test_two_sessions_keep_each_round_once_with_its_own_metadata(store):
    assert store.execute("""
        select session, round, began, event
        from round_info order by session, round
    """).fetchall() == [
        (session, number, datetime(2026, 1, session, tzinfo=UTC), "Synthetic event")
        for session in (1, 2) for number in (1, 2)
    ]


@pytest.mark.parametrize(
    ("team", "opponent", "composition"),
    [
        ("team-a", "team-b", "Aspen, Birch, Cedar, Elm, Maple"),
        ("team-b", "team-a", "Ash, Fir, Oak, Pine, Yew"),
    ],
)
def test_opponent_winner_and_composition_for_each_teammate(store, team, opponent, composition):
    actual = store.execute("""
        select session, round, player, opponent, won, composition
        from player_rounds where team = ? order by session, round, player
    """, [team]).fetchall()
    players = range(5) if team == "team-a" else range(5, 10)
    assert actual == [
        (session, number, f"player-{player}", opponent,
         (team == "team-a") == ((session, number) in {(1, 1), (2, 2)}), composition)
        for session in (1, 2) for number in (1, 2) for player in players
    ]


def test_an_unfinished_series_is_refused(inputs):
    tables, data = inputs()
    (tables / "part.done").unlink()
    with duckdb.connect() as con, pytest.raises(RuntimeError, match="not finished"):
        build(con, tables, data)


def test_a_missing_table_file_is_refused(inputs):
    tables, data = inputs()
    (tables / "positions" / "other.parquet").write_bytes((tables / "positions" / "part.parquet").read_bytes())
    finish(tables, "other", "made up")
    (tables / "positions" / "part.parquet").unlink()
    with duckdb.connect() as con, pytest.raises(RuntimeError, match="not finished for 1 series"):
        build(con, tables, data)


def test_a_session_the_metadata_calls_invalid_is_left_out(inputs):
    tables, data = inputs()
    games = data / "meta" / "games.csv"
    lines = games.read_text(encoding="utf-8").splitlines()
    lines[2] = lines[2].replace("True", "False")
    games.write_text("\n".join(lines), encoding="utf-8")
    with duckdb.connect() as con:
        build(con, tables, data)
        assert con.execute("select distinct session from round_info").fetchall() == [(1,)]


def test_a_database_remembers_the_match_lists_it_was_made_with(inputs):
    tables, data = inputs()
    with duckdb.connect() as con:
        build(con, tables, data)
        kept = json.loads(con.execute("select lists from build_info").fetchall()[0][0])
    assert kept == lists(data) and len(kept) == 4
    (data / "meta" / "teams.csv").unlink()
    assert set(kept) - set(lists(data)) == {"meta/teams.csv"}


def test_changed_match_dates_make_a_new_generation(inputs):
    tables, data = inputs()
    before = generation(tables, data)
    games = data / "meta" / "games.csv"
    games.write_text(games.read_text(encoding="utf-8").replace("2026-01-01", "2026-03-01"), encoding="utf-8")
    assert generation(tables, data) != before


def test_unknown_cast_is_retained_with_null_kind(store):
    assert store.execute("""
        select session, round, ability, kind, t, x, y, vx, vy
        from casts order by session, round, ability
    """).fetchall() == [
        (session, number, ability, kind, 5.0, 1, 2, 3, 4)
        for session in (1, 2) for number in (1, 2)
        for ability, kind in (("future-ability", None), ("trapwire", "placeable"))
    ]


def test_unknown_agent_keeps_its_id_in_the_composition(inputs):
    tables, data = inputs(missing_agent=True)
    with duckdb.connect() as con:
        build(con, tables, data)
        actual = con.execute("""
            select player, agent, composition from player_rounds
            where session = 1 and round = 1 and team = 'team-a' order by player
        """).fetchall()
    assert actual == [
        (f"player-{i}", agent, "Aspen, Birch, Cedar, Elm, agent-a1")
        for i, agent in enumerate(("agent-a1", "Birch", "Cedar", "Aspen", "Elm"))
    ]


@pytest.mark.parametrize("which", ["tables", "data"])
def test_paths_containing_apostrophes(inputs, which):
    tables, data = inputs()
    if which == "tables":
        tables = tables.rename(tables.with_name("coach's tables"))
    else:
        data = data.rename(data.with_name("coach's data"))
    with duckdb.connect() as con:
        build(con, tables, data)
        assert con.execute("select count(*) from matches").fetchone() == (2,)
