import json
import subprocess
import sys
from contextlib import nullcontext
from types import SimpleNamespace

import duckdb
import pytest

from tells import __main__ as launcher
from tells import manifest
from tells.lock import alone


@pytest.fixture
def launch(tmp_path, monkeypatch):
    data = tmp_path / "data"
    cache = tmp_path / "cache"
    site = tmp_path / "screens"
    (data / "val").mkdir(parents=True)
    (data / "val" / "series.csv").write_text("series_id,file,ability_supplement\ns1,val/feed,\n", encoding="utf-8")
    (data / "val" / "feed").touch()
    cache.mkdir()
    site.mkdir()
    (site / "index.html").touch()
    state = SimpleNamespace(
        data=data,
        cache=cache,
        db=cache / "tells.duckdb",
        site=site,
        runs=[],
        checked=[],
        checks={name: {"checked": True} for name in launcher.FILES},
        servers=[],
        threads=[],
        con=object(),
        original_run=launcher.run,
    )
    monkeypatch.setattr(launcher, "DATA_DIR", data)
    monkeypatch.setattr(manifest, "DATA_DIR", data)
    monkeypatch.setattr(launcher, "CACHE_DIR", cache)
    monkeypatch.setattr(launcher, "DB_PATH", state.db)
    monkeypatch.setattr(launcher.api, "SITE", site)
    monkeypatch.setattr(launcher, "run", state.runs.append)
    monkeypatch.setattr(launcher, "connect", lambda: nullcontext(state.con))

    def generation(tables, data_dir):
        assert tables == cache / "tables"
        assert data_dir == data
        return "new-build"

    def current(con, name):
        assert con is state.con
        state.checked.append(name)
        return state.checks[name]

    def thread(*, target, daemon):
        return SimpleNamespace(start=lambda: state.threads.append((target, daemon)))

    monkeypatch.setattr(launcher, "generation", generation)
    state.really_outdated = launcher.outdated
    monkeypatch.setattr(launcher, "outdated", lambda tables: False)
    monkeypatch.setattr(launcher, "alone", lambda job: alone(job, cache))
    monkeypatch.setattr(launcher, "current", current)
    monkeypatch.setattr(launcher.threading, "Thread", thread)
    monkeypatch.setattr(launcher.uvicorn, "run", lambda *args, **kwargs: state.servers.append((args, kwargs)))
    return state


def make_database(path, build, made_as=launcher.FORMAT, listed=None):
    with duckdb.connect(str(path)) as con:
        con.execute("create table build_info(generation varchar, format int, lists varchar)")
        if build is not None:
            con.execute("insert into build_info values (?, ?, ?)", [build, made_as, json.dumps(listed or {})])


@pytest.mark.parametrize("database", ["missing", "old", "current", "no-build-info"])
def test_setup_builds_only_a_missing_or_outdated_database(launch, database):
    if database == "no-build-info":
        with duckdb.connect(str(launch.db)):
            pass
    elif database != "missing":
        make_database(launch.db, "new-build" if database == "current" else "old-build")

    launcher.prepare()

    assert launch.runs == (["extract"] if database == "current" else ["extract", "store"])
    assert launch.checked == list(launcher.FILES)


def test_setup_rebuilds_a_database_with_empty_build_info(launch):
    make_database(launch.db, None)

    launcher.prepare()

    assert launch.runs == ["extract", "store"]


@pytest.mark.parametrize("stale", [(), ("habits",), ("sites",), ("answers",), ("mirror",),
                                   ("habits", "answers"), ("habits", "sites", "answers", "mirror")])
def test_setup_runs_only_stale_checks(launch, stale):
    make_database(launch.db, "new-build")
    for name in stale:
        launch.checks[name] = None

    launcher.prepare()

    assert launch.checked == list(launcher.FILES)
    assert launch.runs == ["extract", *(launcher.MODULES[name] for name in stale)]


def test_extraction_changes_are_seen_before_the_build_decision(launch, monkeypatch):
    make_database(launch.db, "old-build")
    extracted = False

    def run(module):
        nonlocal extracted
        launch.runs.append(module)
        if module == "extract":
            extracted = True

    monkeypatch.setattr(launcher, "run", run)
    monkeypatch.setattr(launcher, "generation", lambda *_: "new-build" if extracted else "old-build")

    launcher.prepare()

    assert launch.runs == ["extract", "store"]


def test_checks_are_read_after_the_database_is_rebuilt(launch, monkeypatch):
    make_database(launch.db, "old-build")
    launch.checks["habits"] = {}

    def run(module):
        launch.runs.append(module)
        if module == "store":
            launch.checks["sites"] = None

    monkeypatch.setattr(launcher, "run", run)

    launcher.prepare()

    assert launch.runs == ["extract", "store", "sites"]


def test_missing_match_data_stops_before_any_work(launch):
    (launch.data / "val" / "series.csv").unlink()

    with pytest.raises(SystemExit) as error:
        launcher.prepare()

    assert "No match data" in str(error.value)
    assert str(launch.data) in str(error.value)
    assert "STL_DATA_DIR" in str(error.value)
    assert launch.runs == []
    assert launch.checked == []


@pytest.mark.parametrize("failed", ["extract", "store", "backtest", "sites", "answers", "mirror"])
def test_failed_step_stops_setup_with_a_command_to_diagnose(launch, monkeypatch, failed):
    make_database(launch.db, "old-build")
    launch.checks = dict.fromkeys(launcher.FILES)
    commands = []

    def subprocess_run(command, **kwargs):
        commands.append((command, kwargs))
        return SimpleNamespace(returncode=int(command[-1] == f"tells.{failed}"))

    monkeypatch.setattr(launcher, "run", launch.original_run)
    monkeypatch.setattr(launcher.subprocess, "run", subprocess_run)
    monkeypatch.setattr(sys, "argv", ["tells", "setup"])

    with pytest.raises(SystemExit) as error:
        launcher.main()

    order = ["extract", "store", "backtest", "sites", "answers", "mirror"]
    assert [command for command, _ in commands] == [
        [sys.executable, "-m", f"tells.{name}"] for name in order[:order.index(failed) + 1]
    ]
    assert all(kwargs == {"stdout": subprocess.DEVNULL, "check": False} for _, kwargs in commands)
    assert f"tells.{failed} failed" in str(error.value)
    assert f"python -m tells.{failed}" in str(error.value)
    assert launch.servers == []


def test_missing_screens_stop_before_connecting_or_serving(launch, monkeypatch):
    (launch.site / "index.html").unlink()
    monkeypatch.setattr(launcher, "connect", lambda: pytest.fail("connected before checking screens"))

    with pytest.raises(SystemExit) as error:
        launcher.serve("127.0.0.1", 8765)

    assert "screens" in str(error.value).lower()
    assert "npm ci" in str(error.value)
    assert "npm run build" in str(error.value)
    assert launch.threads == []
    assert launch.servers == []


def test_serve_warms_up_and_starts_the_configured_server(launch):
    launcher.serve("localhost", 9000)

    assert launch.threads == [(launcher.api.warm_up, True)]
    assert launch.servers == [((launcher.api.app,), {"host": "localhost", "port": 9000})]


def test_default_serve_runs_a_stale_check_first(launch, monkeypatch):
    make_database(launch.db, "new-build")
    launch.checks["sites"] = None
    monkeypatch.setattr(sys, "argv", ["tells"])

    launcher.main()

    assert launch.runs == ["extract", "sites"]
    assert len(launch.servers) == 1


def test_default_serve_extracts_again_when_a_match_file_changed(launch, monkeypatch):
    make_database(launch.db, "new-build")
    monkeypatch.setattr(launcher, "outdated", lambda tables: True)
    monkeypatch.setattr(sys, "argv", ["tells"])

    launcher.main()

    assert launch.runs == ["extract"]


def test_tables_are_outdated_when_a_feed_or_its_marker_changes(launch, monkeypatch, tmp_path):
    feed = tmp_path / "feed"
    feed.write_text("one")
    monkeypatch.setattr(launcher, "series_jobs", lambda: iter([("s1", feed, None)]))
    marker = tmp_path / "s1.done"
    assert launch.really_outdated(tmp_path)
    marker.write_text(json.dumps({"inputs": launcher.fingerprint("s1", feed, None)}))
    assert not launch.really_outdated(tmp_path)
    feed.write_text("another")
    assert launch.really_outdated(tmp_path)
    marker.write_text("{")
    assert launch.really_outdated(tmp_path)


def test_a_missing_check_is_rerun_without_the_match_files(launch, monkeypatch):
    make_database(launch.db, "old-build")
    (launch.data / "val" / "series.csv").unlink()
    launch.checks["sites"] = None
    monkeypatch.setattr(sys, "argv", ["tells"])

    launcher.main()

    assert launch.runs == ["sites"]
    assert len(launch.servers) == 1


@pytest.mark.parametrize("step", ["serve", "setup"])
def test_a_corrected_match_list_is_not_ignored_without_the_match_files(launch, monkeypatch, step):
    make_database(launch.db, "old-build", listed=launcher.lists(launch.data))
    (launch.data / "val" / "feed").unlink()
    with open(launch.data / "val" / "series.csv", "a", encoding="utf-8") as file:
        file.write("s2,val/other,\n")
    monkeypatch.setattr(sys, "argv", ["tells", step])

    with pytest.raises(SystemExit) as error:
        launcher.main()

    assert "val/series.csv changed" in str(error.value)
    assert launch.runs == launch.servers == []


def test_an_older_database_is_not_served_without_the_match_files(launch, monkeypatch):
    make_database(launch.db, "old-build", made_as=launcher.FORMAT - 1)
    (launch.data / "val" / "series.csv").unlink()
    monkeypatch.setattr(sys, "argv", ["tells"])

    with pytest.raises(SystemExit) as error:
        launcher.main()

    assert "another version" in str(error.value)
    assert launch.runs == launch.servers == []


@pytest.mark.parametrize("removed", ["series.csv", "feed"])
def test_a_finished_database_is_served_without_the_match_files(launch, monkeypatch, removed):
    make_database(launch.db, "old-build", listed=launcher.lists(launch.data))
    (launch.data / "val" / removed).unlink()
    monkeypatch.setattr(sys, "argv", ["tells"])

    launcher.main()

    assert launch.runs == []
    assert len(launch.servers) == 1


@pytest.mark.parametrize("step,has_database", [("serve", False), ("serve", True), ("setup", False),
                                               ("setup", True)])
def test_cli_routes_setup_and_serve(launch, monkeypatch, step, has_database):
    if has_database:
        make_database(launch.db, "new-build")
    monkeypatch.setattr(sys, "argv", ["tells", step, "--host", "localhost", "--port", "9000"])

    launcher.main()

    assert launch.runs == (["extract", "store"] if not has_database else ["extract"] if step == "setup" else [])
    assert launch.servers == ([((launcher.api.app,), {"host": "localhost", "port": 9000})]
                              if step == "serve" else [])


def test_default_serve_rebuilds_an_outdated_database(launch, monkeypatch):
    make_database(launch.db, "old-build")
    monkeypatch.setattr(sys, "argv", ["tells"])

    launcher.main()

    assert launch.runs == ["extract", "store"]
    assert launch.servers == [((launcher.api.app,), {"host": "127.0.0.1", "port": 8765})]
