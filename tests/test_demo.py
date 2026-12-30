import importlib.util
import json
import sys
from io import BytesIO

import duckdb
import pytest

from tells import __main__ as launcher
from tells import demo
from tells.known_answers import PLANTED, score
from tells.scout import Filters, options, utility


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    root = tmp_path_factory.mktemp("demo")
    demo.make(root, demo.Season(seed=3, meetings=1))
    return root


@pytest.fixture
def con(folder):
    with duckdb.connect(str(folder / "tells.duckdb"), read_only=True) as opened:
        yield opened


def count(con, query):
    return con.execute(query).fetchall()[0][0]


def test_the_real_build_keeps_every_made_up_round_with_ten_players(con):
    rounds = 2 * 45 * 2 * demo.ROUNDS
    assert count(con, "select count(*) from round_info") == rounds
    assert count(con, "select count(*) from player_rounds") == 10 * rounds
    assert count(con, "select count(distinct event) from round_info") == 2


def test_nobody_acts_after_dying(con):
    dead = "join kills k using (series, session, game, round) where k.victim = a.player and a.t > k.t"
    assert count(con, f"select count(*) from casts a {dead}") == 0
    assert count(con, f"select count(*) from positions a {dead}") == 0
    assert count(con, "select count(*) from kills a join kills k using (series, session, game, round)"
                      " where k.victim = a.killer and a.t > k.t") == 0


def test_every_map_and_team_can_be_picked(con):
    found = options(con)
    assert {m["map"] for m in found["maps"]} == set(demo.MAPS)
    assert len(found["teams"]) == 20
    assert all(team["id"].startswith("demo-") for team in found["teams"])


def test_habits_show_up_in_the_scouting_report(con):
    found = utility(con, Filters("demo-v1", "lotus", "defender"))
    assert found["findings"]
    assert all(f["peers"]["rounds"] > 0 for f in found["findings"])


def test_a_made_up_database_says_so_and_an_ordinary_one_does_not(con, folder):
    assert demo.is_made_up(con)
    assert demo.up_to_date(folder / "tells.duckdb")
    with duckdb.connect() as plain:
        assert not demo.is_made_up(plain)


def test_the_same_seed_makes_the_same_season():
    first, second = (demo.Season(seed=5, meetings=0).teams for _ in range(2))
    assert str(first) == str(second)


def test_made_up_matches_never_replace_real_ones(monkeypatch, tmp_path):
    monkeypatch.setattr(demo, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(demo, "DATA_DIR", tmp_path / "elsewhere")
    with pytest.raises(SystemExit, match="python -m tells demo"):
        demo.main()
    assert not any(tmp_path.iterdir())


@pytest.mark.parametrize("damage", ["not a database", "no mark", "empty mark", "odd mark", "old mark"])
def test_a_damaged_or_old_demo_counts_as_missing(tmp_path, damage):
    path = tmp_path / "tells.duckdb"
    if damage == "not a database":
        path.write_bytes(b"half written")
    else:
        with duckdb.connect(str(path)) as made:
            made.execute({"no mark": "create table other(x int)", "empty mark": "create table made_up(code varchar)",
                          "odd mark": "create table made_up(x int)", "old mark": "create table made_up as select 'old' as code"}[damage])
    assert not demo.up_to_date(path)


@pytest.mark.parametrize("change", ["drop table {0}", "delete from {0}"])
@pytest.mark.parametrize("table", demo.BUILT)
def test_a_demo_that_lost_a_table_counts_as_missing(tmp_path, monkeypatch, table, change):
    path = tmp_path / "tells.duckdb"
    monkeypatch.setattr(demo, "made_by", lambda: "now")
    with duckdb.connect(str(path)) as made:
        for name in (*demo.BUILT, "revives"):
            made.execute(f"create table {name} as select 1 as x")
        made.execute("create table made_up as select 'now' as code")
    assert demo.up_to_date(path)
    with duckdb.connect(str(path)) as made:
        made.execute(change.format(table))
    assert not demo.up_to_date(path)


def test_a_second_launch_uses_the_demo_the_first_one_made(monkeypatch, tmp_path):
    found, made = iter([False, True]), []
    monkeypatch.setattr(demo, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(demo, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(demo, "up_to_date", lambda path: next(found))
    monkeypatch.setattr(demo, "make", made.append)
    demo.main()
    assert not made


@pytest.fixture
def capture():
    spec = importlib.util.spec_from_file_location("capture", demo.ROOT / "docs" / "showcase" / "capture.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("teams", [[], [{"id": "42"}], [{"id": "demo-v1"}, {"id": "42"}]])
def test_real_matches_are_never_photographed(monkeypatch, capture, teams):
    shots = []
    monkeypatch.setattr(capture, "urlopen", lambda url, timeout: BytesIO(json.dumps({"teams": teams}).encode()))
    monkeypatch.setattr(capture, "shoot", lambda *args, **kwargs: shots.append(args))
    monkeypatch.setattr(sys, "argv", ["capture.py", "browser", "--only", "demo-brief"])
    with pytest.raises(SystemExit, match="isn't showing made-up matches"):
        capture.main()
    assert not shots


def test_a_failed_evidence_command_stops_the_capture(capture):
    with pytest.raises(SystemExit, match="left alone"):
        capture.run(sys.executable, "-c", "print('half'); raise SystemExit(2)")


@pytest.mark.parametrize("fails", [False, True])
def test_demo_command_uses_its_own_folder(monkeypatch, tmp_path, fails):
    seen = []

    def run(command, env, check):
        seen.append((command[2:], env["TELLS_CACHE_DIR"], env["STL_DATA_DIR"]))
        return type("Done", (), {"returncode": int(fails)})

    monkeypatch.setattr(launcher, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(launcher.subprocess, "run", run)
    monkeypatch.setattr(sys, "argv", ["tells", "demo", "--port", "9001"])
    own = (str(tmp_path / "demo"), str(tmp_path / "demo" / "data"))
    if fails:
        with pytest.raises(SystemExit):
            launcher.main()
        assert seen == [(["tells.demo"], *own)]
    else:
        launcher.main()
        assert seen == [(["tells.demo"], *own), (["tells", "--host", "127.0.0.1", "--port", "9001"], *own)]


def test_score_counts_real_patterns_and_wrong_passes():
    rows = [(key, "held") for key in PLANTED]
    total = score(rows)
    assert total["found"] == total["real"] > 0
    assert total["fooled"] == total["empty"] > 0
    assert score([(key, "failed") for key in PLANTED])["fooled"] == 0
