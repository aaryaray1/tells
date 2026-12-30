import ast
from collections import Counter, defaultdict
from pathlib import Path
from shutil import copyfile

import duckdb
import numpy as np
import pandas as pd
import pytest

from tells import __main__ as launcher
from tells import api, demo, known_answers
from tells.abilities import CATALOGUE
from tells.backtest import cutoffs
from tells.sites import SITES

KEY = ("series", "session", "game", "round")


@pytest.fixture(scope="module")
def season(tmp_path_factory):
    folder = tmp_path_factory.mktemp("demo-claims")
    intended, periods = {}, {}
    route, play_map = demo.Season.route, demo.Season.play_map

    def record_route(self, plan, team, i, side, site, lean, smoke):
        if side == "attacker" and i == 0:
            row = self.rows["rounds"][-1]
            intended[tuple(row[k] for k in KEY)] = site
        return route(self, plan, team, i, side, site, lean, smoke)

    def record_map(self, key, league, name, pair, late):
        periods[(key["series"], key["game"])] = late
        return play_map(self, key, league, name, pair, late)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(demo.Season, "route", record_route)
        patch.setattr(demo.Season, "play_map", record_map)
        made = demo.Season(seed=3, meetings=1)
    demo.make(folder, made)
    return made, folder, intended, periods


@pytest.fixture(scope="module")
def con(season):
    with duckdb.connect(str(season[1] / "tells.duckdb"), read_only=True) as db:
        yield db


def test_same_seed_reproduces_every_table(season):
    first = season[0]
    second = demo.Season(seed=3, meetings=1)
    assert first.meta == second.meta
    assert first.series == second.series
    for table in set(demo.TABLES) - {"positions"}:
        assert first.rows[table] == second.rows[table], table
    paths1, paths2 = first.rows["positions"], second.rows["positions"]
    assert len(paths1) == len(paths2) > 0
    assert [row[0] for row in paths1] == [row[0] for row in paths2]
    for column in range(1, 4):
        assert [len(row[column]) for row in paths1] == [len(row[column]) for row in paths2]
        np.testing.assert_array_equal(
            np.concatenate([row[column] for row in paths1]),
            np.concatenate([row[column] for row in paths2]),
        )
    for table, frame in second.frames().items():
        pd.testing.assert_frame_equal(pd.read_parquet(season[1] / "tables" / table / "demo.parquet"), frame)


def test_identities_are_unique_and_names_do_not_cross_leagues(season):
    made = season[0]
    team_ids = [team["id"] for team in made.teams.values()]
    assert len(team_ids) == len(set(team_ids)) == 20
    players = {(row["player"], row["name"], row["team"]) for row in made.rows["players"]}
    assert len(players) == len({row[0] for row in players}) == 100
    assert len(players) == len({row[1] for row in players})
    assert not set(team_ids) & {row[0] for row in players}
    leagues = {name: league for league, (_, *names) in demo.LEAGUES.items() for name in names}
    assert len(leagues) == 20
    player_leagues = defaultdict(set)
    for _, name, team in players:
        team_name = next(name for name, info in made.teams.items() if info["id"] == team)
        player_leagues[name].add(leagues[team_name])
    assert all(len(found) == 1 for found in player_leagues.values())


def test_five_per_side_and_halftime_swap(con):
    bad_lineups = con.execute("""
        select count(*) from (
            select series, session, game, round, side, count(*) as n, count(distinct player) as players,
                   count(distinct team) as teams
            from player_rounds group by all
        ) where side not in ('attacker', 'defender') or n != 5 or players != 5 or teams != 1
    """).fetchone()[0]
    bad_rounds = con.execute("""
        select count(*) from (
            select r.series, r.session, r.game, r.round, r.attack, r.defense,
                   count(*) as n,
                   count(*) filter (where (p.side = 'attacker' and p.team = r.attack)
                                       or (p.side = 'defender' and p.team = r.defense)) as correct
            from round_info r left join player_rounds p using (series, session, game, round) group by all
        ) where n != 10 or correct != 10 or attack = defense
    """).fetchone()[0]
    games = con.execute("""
        select series, session, game, list(round order by round),
               list(attack order by round), list(defense order by round)
        from round_info group by all
    """).fetchall()
    assert games and bad_lineups == bad_rounds == 0
    for _, _, _, rounds, attacks, defenses in games:
        assert rounds == list(range(1, demo.ROUNDS + 1))
        half = demo.ROUNDS // 2
        assert attacks == [attacks[0]] * half + [defenses[0]] * half
        assert defenses == [defenses[0]] * half + [attacks[0]] * half


def test_plants_match_the_attacked_site_and_round_time(con, season):
    intended = season[2]
    plants = con.execute("""
        select series, session, game, round, map, plant_t, length, plant_x, plant_y
        from round_info where plant_t is not null
    """).fetchall()
    assert plants and len(intended) == 2 * 45 * 2 * demo.ROUNDS
    for series, session, game, number, name, t, length, x, y in plants:
        nearest = min(SITES[name], key=lambda site: (x - SITES[name][site][0]) ** 2 + (y - SITES[name][site][1]) ** 2)
        assert nearest == intended[(series, session, game, number)]
        assert 0 <= t <= length


def test_no_actions_after_death_and_no_duplicate_deaths(con):
    assert con.execute("""
        select count(*) from (select series, session, game, round, victim, count(*) as n
                              from kills group by all having n > 1)
    """).fetchone()[0] == 0
    for table, player in (("casts", "player"), ("positions", "player"), ("kills", "killer")):
        count = con.execute(f"""
            select count(*) from {table} a join kills d using (series, session, game, round)
            where a.{player} = d.victim and a.t > d.t
        """).fetchone()[0]
        assert count == 0, table


def test_casts_match_agent_and_starting_charges(season):
    made = season[0]
    players = {(*[row[k] for k in KEY], row["player"]): row for row in made.rows["players"]}
    counts = Counter()
    assert made.rows["casts"]
    for cast in made.rows["casts"]:
        key = (*[cast[k] for k in KEY], cast["player"])
        player = players[key]
        ability = cast["ability"]
        assert ability in CATALOGUE
        assert CATALOGUE[ability].agent == player["agent"].removeprefix("demo-")
        counts[(*key, ability)] += 1
    for (*key, ability), count in counts.items():
        charges = ast.literal_eval(players[tuple(key)]["charges"])
        assert count <= charges.get(ability, 0)


@pytest.mark.parametrize("ability,changes", [
    ("flashpoint", True), ("paranoia", True), ("trapwire", False),
    ("alarmbot", False), ("spycam", False), ("recon-bolt", False), ("owl-drone", False),
])
def test_habits_change_only_for_flashes(season, ability, changes):
    made = season[0]
    for league, (_, *names) in demo.LEAGUES.items():
        for name in demo.MAPS:
            for side in ("attacker", "defender"):
                player = made.teams[names[0]]["id"] + "-1"
                before = made.taste_for(player, league, name, side, ability, False).copy()
                after = made.taste_for(player, league, name, side, ability, True).copy()
                assert np.array_equal(before, after) is not changes
                np.testing.assert_array_equal(after, made.taste_for(player, league, name, side, ability, True))


def test_habit_period_matches_the_test_date(con, season):
    cuts = cutoffs(con)
    games = con.execute("""
        select series, event, min(began), max(began) + interval 6 hour, list(game)
        from matches group by series, event
    """).fetchall()
    seen = Counter()
    for series, event, began, ended, game_ids in games:
        league = "Game Changers" if event.startswith("Game Changers") else "VCT"
        if began >= cuts[league]:
            assert all(season[3][(series, game)] for game in game_ids)
            seen["later"] += 1
        elif ended < cuts[league]:
            assert not any(season[3][(series, game)] for game in game_ids)
            seen["earlier"] += 1
    assert seen["earlier"] and seen["later"]


@pytest.mark.parametrize("marked", [False, True])
def test_api_labels_databases_by_marker(monkeypatch, season, tmp_path, marked):
    path = tmp_path / "options.duckdb"
    copyfile(season[1] / "tells.duckdb", path)
    with duckdb.connect(str(path)) as db:
        if not marked:
            db.execute("drop table made_up")
        monkeypatch.setattr(api, "database", lambda: db)
        api.all_options.cache_clear()
        try:
            options = api.all_options()
            assert options["madeUp"] is marked
            assert len(options["teams"]) == 20
        finally:
            api.all_options.cache_clear()


@pytest.mark.parametrize("state", [
    "missing",
    "outdated",
    "empty_marker",
    "missing_code",
    "corrupt",
    "current_incomplete",
])
def test_bad_demo_database_is_replaced_before_serving(monkeypatch, season, tmp_path, state):
    source = season[1]
    folder = tmp_path / "demo"
    folder.mkdir()
    path = folder / "tells.duckdb"
    if state == "corrupt":
        path.write_bytes(b"not a duckdb database")
    elif state != "missing":
        with duckdb.connect(str(path)) as db:
            if state == "outdated":
                db.execute("create table made_up as select 'old' as code")
            elif state == "current_incomplete":
                db.execute("create table made_up as select ? as code", [demo.made_by()])
            elif state == "empty_marker":
                db.execute("create table made_up (code varchar)")
            else:
                db.execute("create table made_up (wrong_column varchar)")
    monkeypatch.setattr(demo, "CACHE_DIR", folder)
    monkeypatch.setattr(demo, "DATA_DIR", folder / "data")
    monkeypatch.setattr(demo, "DB_PATH", path)
    monkeypatch.setattr(demo, "Season", lambda: season[0])
    monkeypatch.setattr(demo, "write", lambda made, target: (source / "tables", source / "data"))
    monkeypatch.setattr(launcher, "CACHE_DIR", tmp_path)
    calls = []

    def run(command, env, check):
        calls.append(command[2:])
        assert Path(env["TELLS_CACHE_DIR"]) == folder
        if command[2] == "tells.demo":
            demo.main()
        else:
            assert demo.up_to_date(path)
            with duckdb.connect(str(path), read_only=True) as db:
                assert db.execute("select count(*) from round_info").fetchone()[0] > 0
        return type("Done", (), {"returncode": 0})()

    monkeypatch.setattr(launcher.subprocess, "run", run)
    launcher.demo("127.0.0.1", 8765)
    assert [call[0] for call in calls] == ["tells.demo", "tells"]
    assert demo.up_to_date(path)


def test_current_demo_database_is_not_rebuilt(monkeypatch, season):
    folder = season[1]
    monkeypatch.setattr(demo, "CACHE_DIR", folder)
    monkeypatch.setattr(demo, "DATA_DIR", folder / "data")
    monkeypatch.setattr(demo, "DB_PATH", folder / "tells.duckdb")
    monkeypatch.setattr(demo, "make", lambda *_: pytest.fail("A current database was rebuilt"))
    demo.main()


def test_score_does_not_count_untested_as_found_or_fooled():
    real = next(key for key, planted in known_answers.PLANTED.items() if planted)
    empty = next(key for key, planted in known_answers.PLANTED.items() if not planted)
    assert known_answers.score([(real, "untested"), (empty, "untested")]) == {
        "real": 1, "found": 0, "empty": 1, "fooled": 0,
    }
    assert known_answers.score([(real, "held"), (empty, "held")]) == {
        "real": 1, "found": 1, "empty": 1, "fooled": 1,
    }


@pytest.mark.parametrize("other", [
    "failed", "untested", None,
])
def test_pattern_must_hold_on_every_map(monkeypatch, tmp_path, other):
    key = ("habits", "placeable", "VCT")
    with duckdb.connect(str(tmp_path / "tells.duckdb")):
        pass
    monkeypatch.setattr(known_answers, "PLANTED", {key: True})
    monkeypatch.setattr(known_answers, "MAPS", ("first", "second"))
    monkeypatch.setattr(known_answers.results, "FILES", ())

    def checks(tests, name, leagues, opponents):
        status = "held" if name == "first" else other
        return [{"part": "habits", "name": "placeable", "status": status}] if status else []

    monkeypatch.setattr(known_answers.brief, "checks", checks)
    verdict = known_answers.verdicts(tmp_path)[key]
    assert verdict != "held"
    assert known_answers.score([(key, verdict)])["found"] == 0