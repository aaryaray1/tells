import duckdb
import pandas as pd
import pytest

from tells import brief, mirror
from tells.scout import Filters

HABIT = {"low": 0.1, "leagueLow": 0.1, "gain": 0.2, "leagueGain": 0.2, "habits": 9, "rounds": 90, "series": 5, "players": 5}


def site_test(low=0.1, tested_map="ascent", series=5):
    return {"generalOverLeague": {"low": low, "series": series, "right": 8, "usual": 5, "rounds": 10, "maps": {tested_map: 10}}, "maps": {"ascent": {"rounds": 10}}}


def result_set(*, habits=None, sites=None, answers=None, mirror=None):
    return {"habits": habits, "sites": sites, "answers": answers, "mirror": mirror}


@pytest.fixture
def con():
    with duckdb.connect(":memory:") as db:
        db.execute("""create table player_rounds (
            series varchar, session varchar, game int, round int, player varchar, name varchar,
            team varchar, side varchar, agent varchar, weapon varchar, map varchar,
            patch varchar, composition varchar, began timestamp, event varchar, won boolean
        )""")
        db.execute("""create table positions (
            series varchar, session varchar, game int, round int, player varchar,
            t double, x double, y double
        )""")
        db.execute("""create table casts (
            series varchar, session varchar, game int, round int, player varchar,
            ability varchar, kind varchar, t double, x double, y double, vx double, vy double
        )""")
        yield db


def add_round(con, number, *, player="p", side="defender", agent="a", map_name="ascent", weapon="Operator"):
    con.execute("""insert into player_rounds values
        ('s', 'session', ?, ?, ?, ?, 'them', ?, ?, ?, ?, '1', 'a', '2026-01-01', 'VCT', true)
    """, [1 if map_name == "ascent" else 2, number, player, player, side, agent, weapon, map_name])


def test_habits_require_their_own_kind_and_league(monkeypatch):
    passed, failed = HABIT, HABIT | {"low": -0.1}
    results = result_set(habits={"brief": {"placeable": {"VCT": passed, "Game Changers": failed},
                                             "smoke": {"VCT": failed, "Game Changers": passed}}})
    found = brief.checks(results, "ascent", ["VCT", "Game Changers"], [])
    findings = [{"kind": kind, "league": league, "edge": edge, "hits": 4, "rounds": 5, "maps": 1, "expected": 0.5,
                 "player": f"{kind} {league}", "ability": "x"}
                for kind, league, edge in [("placeable", "VCT", 0.2), ("placeable", "Game Changers", 0.3),
                                           ("smoke", "VCT", 0.4), ("smoke", "Game Changers", 0.5),
                                           ("smoke", "Game Changers", 0)]]
    monkeypatch.setattr(brief.scout, "utility", lambda con, filters, kinds, limit, weights: {"findings": findings})
    shown = brief.habits(None, Filters("them", "ascent"), brief.held(found, "habits"))
    assert [(f["kind"], f["league"], f["forecast"], f["expected"]) for f in shown] == [
        ("placeable", "VCT", True, 0.5), ("placeable", "Game Changers", False, None), ("smoke", "VCT", False, None)]
    assert all((f["hits"], f["rounds"], f["maps"]) == (4, 5, 1) for f in shown)


def test_a_habit_must_be_common_enough_to_plan_around(monkeypatch):
    base = {"kind": "smoke", "league": "VCT", "ability": "x", "edge": 0.1}
    findings = [base | {"player": "rare", "expected": 0.19}, base | {"player": "common", "expected": 0.2},
                base | {"player": "common", "expected": 0.9}]
    monkeypatch.setattr(brief.scout, "utility", lambda con, filters, kinds, limit, weights: {"findings": findings})
    shown = brief.habits(None, Filters("them", "ascent"), {("smoke", "VCT")})
    assert [(f["player"], f["expected"]) for f in shown] == [("common", 0.2)]


@pytest.mark.parametrize("result", [None, {}, {"kinds": {}}, {"kinds": {"placeable": {}}}])
def test_absent_habit_results_are_untested(result):
    found = brief.checks(result_set(habits=result), "ascent", ["VCT"], ["VCT"])
    assert all(c["status"] == "untested" for c in found)


@pytest.mark.parametrize("result", [None, {}])
def test_missing_result_container_is_untested(result):
    found = brief.checks(result, "ascent", ["VCT"], ["VCT"])
    assert all(c["status"] == "untested" for c in found)


@pytest.mark.parametrize(("part", "result"), [
    ("habits", {"brief": {"placeable": {"VCT": {"low": 0.1}}}}),
    ("sites", {"leagues": {"VCT": {"maps": {"ascent": {"rounds": 1}}}}}),
    ("answers", {"leagues": {"VCT": {"brief": {"low": 0.1, "series": 9, "maps": {"ascent": 9}}}}}),
    ("mirror", {"metrics": {"early": {"VCT": {"weakest": 0.1, "behind": {"low": 0.1, "teams": 8, "series": 9}}}}}),
])
def test_partial_results_are_untested(part, result):
    results = result_set() | {part: result}
    found = brief.checks(results, "ascent", ["VCT"], ["VCT"])
    assert all(c["status"] == "untested" for c in found)


@pytest.mark.parametrize(("low", "over", "expected"), [
    (0.0, 0.1, "failed"), (0.1, 0.0, "failed"), (0.1, 0.1, "held"), (float("nan"), 0.1, "untested"),
])
def test_habit_thresholds_are_strict(low, over, expected):
    assert brief.status("habits", HABIT | {"low": low, "leagueLow": over}) == expected


def test_a_pass_on_too_few_series_or_players_does_not_count():
    assert brief.status("habits", HABIT | {"series": 4}) == "untested"
    assert brief.status("habits", HABIT | {"players": 4}) == "untested"
    assert brief.status("sites", site_test(series=4)) == "untested"
    smoke = {"low": 0.1, "right": 9, "usual": 5, "known": 10, "maps": {"ascent": 10}}
    assert brief.status("smokes", {"brief": smoke | {"series": 4}}) == "untested"
    assert brief.status("smokes", {"brief": smoke | {"series": 5}}) == "held"


def test_a_fix_needs_earlier_results_to_predict_later_ones():
    behind = {"low": 0.1, "later": 0.2, "high": 0.3, "teams": 8, "series": 9}
    assert brief.status("fixes", {"weakest": 0.1, "behind": behind}) == "held"
    assert brief.status("fixes", {"weakest": 0.0, "low": 0.1, "behind": behind}) == "failed"
    assert brief.status("fixes", {"weakest": 0.1, "behind": behind | {"series": 4}}) == "untested"


def test_losing_to_an_exact_rival_is_a_failure_not_a_missing_check():
    assert brief.status("habits", HABIT | {"gain": None, "low": -1.0}) == "failed"


def test_smoke_reads_need_scored_calls_on_the_same_map():
    test = {"brief": {"low": 0.1, "right": 9, "usual": 5, "known": 10, "series": 5, "maps": {"ascent": 10}}}
    for name, expected in (("ascent", "held"), ("icebox", "untested")):
        found = brief.checks(result_set(answers={"leagues": {"VCT": test}}), name, ["VCT"], [])
        assert [c["status"] for c in found if c["part"] == "smokes"] == [expected]


def test_site_test_requires_the_requested_map_in_each_league():
    results = result_set(sites={"leagues": {
        "VCT": site_test(), "Game Changers": site_test(tested_map="bind"),
    }})
    found = brief.checks(results, "ascent", ["VCT", "Game Changers"], [])
    assert {c["league"]: c["status"] for c in found if c["part"] == "sites"} == {
        "VCT": "held", "Game Changers": "untested",
    }
    assert brief.held(found, "sites") == {("sites", "VCT")}


@pytest.mark.parametrize(("tested_map", "expected"), [("ascent", 1), ("bind", 0)])
def test_report_shows_sites_only_when_the_map_was_tested(con, monkeypatch, tested_map, expected):
    add_round(con, 1, side="attacker")
    result = result_set(sites={"leagues": {"VCT": site_test(tested_map=tested_map)}})
    lean = {"lean": "A", "rounds": 4, "maps": 1, "othersRounds": 30, "othersMaps": 5,
            "sites": [{"site": "A", "hits": 3, "othersHits": 20}, {"site": "B", "hits": 1, "othersHits": 10}]}
    monkeypatch.setattr(brief.sites, "site_reads", lambda *args: {"leans": [lean]})
    monkeypatch.setattr(brief.answers, "report", lambda *args: {"answers": []})
    out = brief.report(con, Filters("them", "ascent"), "us", result, None, None, empty_tables())
    assert len(out["sides"]["attacker"]["sites"]) == expected


def test_site_reads_exclude_a_league_that_failed_its_check(con, monkeypatch):
    add_round(con, 1, side="attacker")
    add_round(con, 2, side="defender")
    con.execute("update player_rounds set event = 'Game Changers' where round = 1")
    con.execute("""create table round_info (
        series varchar, session varchar, game int, round int, plant_t double
    )""")
    con.execute("insert into round_info values ('s', 'session', 1, 1, 30)")
    rows = [{"series": "s", "session": "session", "game": 1, "round": 1,
             "team": "them", "site": "A", "lean": "A"}]
    rows += [{"series": f"peer{i}", "session": "session", "game": 1, "round": 1,
              "team": "peer", "site": "A", "lean": "A"} for i in range(30)]
    rounds = pd.DataFrame(rows)
    spots = rounds.iloc[:0][["series", "session", "game", "round"]].assign(player=[], x=[], y=[])
    result = result_set(sites={"leagues": {
        "VCT": site_test(), "Game Changers": site_test(low=-0.1),
    }})
    monkeypatch.setattr(brief.answers, "report", lambda *args: {"answers": []})
    out = brief.report(con, Filters("them", "ascent"), "us", result, (rounds, spots), None, empty_tables())
    assert out["sides"]["attacker"]["sites"] == []


def test_smokes_exclude_contradictions_and_unchecked_leagues(monkeypatch):
    def answer(league, breaks, x):
        return {"ability": "smoke", "agent": "a", "league": league, "x": x, "y": 0, "time": 5,
                "call": "A", "breaks": breaks, "basis": {"right": 12, "rounds": 15, "maps": 3},
                "theirs": {"right": 3, "rounds": 5, "maps": 2}}

    found = [answer("VCT", True, 1), answer("Game Changers", False, 2), answer("VCT", False, 3)]
    monkeypatch.setattr(brief.answers, "report", lambda *args: {"answers": found})
    shown = brief.smoke_reads(None, None, Filters("them", "ascent"), "us", {("smokes", "VCT")})
    assert [a["x"] for a in shown] == [3]
    assert shown[0]["basis"] == {"right": 12, "rounds": 15, "maps": 3}
    assert shown[0]["theirs"] == {"right": 3, "rounds": 5, "maps": 2}


def metric_table(own_bad, other_bad=0):
    rows = []
    for league in ("VCT", "Game Changers"):
        for team, count in (("us", own_bad if league == "VCT" else 5), ("peer", other_bad)):
            for series in range(5):
                for i in range(5):
                    key = f"{league}-{team}-{series}"
                    rows.append({"league": league, "team": team, "group": league, "series": key,
                                 "game_id": key, "round_id": f"{key}-{i}", "bad": float(i < count),
                                 "peers": other_bad / 5})
    return pd.DataFrame(rows)


def test_fixes_require_worse_and_persistence_in_our_league_and_order_by_gap(monkeypatch):
    monkeypatch.setattr(mirror, "METRICS", ("untraded", "early", "unused", "fourth", "better", "unheld"))
    monkeypatch.setattr(mirror, "MIN_CHANCES", 20)
    monkeypatch.setattr(mirror, "MIN_PEER_CHANCES", 20)
    tables = {name: metric_table(bad) for name, bad in
              [("untraded", 3), ("early", 5), ("unused", 4), ("fourth", 2), ("unheld", 5)]}
    tables["better"] = metric_table(1, other_bad=4)
    tables["unheld"] = tables["unheld"][tables["unheld"].league == "VCT"]
    passed = {(name, "VCT") for name in ("untraded", "early", "unused", "fourth", "better")}
    passed.add(("unheld", "Game Changers"))
    shown = brief.fixes(tables, "us", passed)
    assert [f["metric"] for f in shown] == ["early", "unused", "untraded"]
    for fix in shown:
        assert (fix["matched"]["rounds"], fix["matched"]["maps"]) == (25, 5)
        assert (fix["others"]["rounds"], fix["others"]["maps"]) == (25, 5)


@pytest.mark.parametrize(("own_bad", "other_bad", "passed", "expected"), [
    (5, 0, {("early", "VCT")}, ["early"]),
    (1, 4, {("early", "VCT")}, []),
    (5, 0, set(), []),
    (5, 0, {("early", "Game Changers")}, []),
])
def test_fix_requires_both_worse_and_a_check_in_its_own_league(
    monkeypatch, own_bad, other_bad, passed, expected,
):
    monkeypatch.setattr(mirror, "METRICS", ("early",))
    monkeypatch.setattr(mirror, "MIN_CHANCES", 20)
    monkeypatch.setattr(mirror, "MIN_PEER_CHANCES", 20)
    table = metric_table(own_bad, other_bad)
    table = table[table.league == "VCT"]
    assert [fix["metric"] for fix in brief.fixes({"early": table}, "us", passed)] == expected


@pytest.mark.parametrize("held", [brief.MIN_HELD - 1, brief.MIN_HELD])
def test_operator_covers_all_maps_only_on_the_selected_side_and_combines_agents(con, held):
    for n in range(held):
        add_round(con, n, agent="a" if n < 10 else "b", map_name="ascent" if n < 10 else "bind")
    for n in range(12):
        add_round(con, n + 100, player="q", map_name="bind")
        add_round(con, n + 200, player="other", side="attacker", map_name="bind")
    out = brief.operator(con, Filters("them", "ascent", side="defender", player="irrelevant"))
    assert (out["rounds"], out["held"], out["maps"]) == (held + 12, held + 12, 2)
    assert (out["main"]["player"], out["main"]["rounds"]) == ("p", held)
    assert out["main"]["phases"] == []


def test_operator_is_empty_below_minimum(con):
    for n in range(brief.MIN_HELD - 1):
        add_round(con, n)
    assert brief.operator(con, Filters("them", "ascent", side="defender")) == {
        "rounds": brief.MIN_HELD - 1, "held": brief.MIN_HELD - 1, "maps": 1, "sideMaps": 1, "main": None,
    }


def test_directions_keep_both_team_and_peer_samples(monkeypatch):
    lean = {"lean": "A", "rounds": 4, "maps": 2, "othersRounds": 30, "othersMaps": 5,
            "sites": [{"site": "A", "hits": 1, "othersHits": 10},
                      {"site": "B", "hits": 3, "othersHits": 20}]}
    monkeypatch.setattr(brief.sites, "site_reads", lambda *args: {"leans": [lean]})
    assert brief.directions(None, Filters("them", "ascent"), None) == [{
        "lean": "A", "site": "B", "call": "B", "against": None, "hits": 3, "rounds": 4, "maps": 2,
        "othersHits": 20, "othersRounds": 30, "othersMaps": 5,
    }]


@pytest.mark.parametrize(("rounds", "hits", "against"), [
    (10, 6, {"site": "A", "hits": 6}), (9, 6, None), (10, 5, None),
])
def test_a_direction_says_when_the_teams_own_plants_disagree(monkeypatch, rounds, hits, against):
    lean = {"lean": "A", "rounds": rounds, "maps": 5, "othersRounds": 30, "othersMaps": 5,
            "sites": [{"site": "B", "hits": rounds - hits, "othersHits": 20}, {"site": "A", "hits": hits, "othersHits": 10}]}
    monkeypatch.setattr(brief.sites, "site_reads", lambda *args: {"leans": [lean]})
    assert brief.directions(None, Filters("them", "ascent"), None)[0]["against"] == against


def operator_with_phases(con):
    for n in range(brief.MIN_HELD):
        add_round(con, n, map_name="ascent" if n < 10 else "bind")
        con.execute("insert into positions values ('s', 'session', ?, ?, 'p', 5, 0, 0)",
                    [1 if n < 10 else 2, n])
    return brief.operator(con, Filters("them", "ascent", side="defender"))["main"]


def test_operator_player_counts_include_map_samples(con):
    main = operator_with_phases(con)
    assert (main["rounds"], main["maps"]) == (20, 2)


def test_operator_phase_counts_include_map_samples(con):
    main = operator_with_phases(con)
    assert [(p["rounds"], p["maps"]) for p in main["phases"]] == [(20, 2)]


def empty_tables():
    columns = ["league", "team", "group", "series", "game_id", "round_id", "bad", "peers"]
    return {name: pd.DataFrame(columns=columns) for name in mirror.METRICS}


def test_unlabelled_map_still_has_a_brief_without_site_or_smoke_reads(con, monkeypatch):
    add_round(con, 1, map_name="unlabelled")
    monkeypatch.setattr(brief.sites, "site_reads", lambda *args: pytest.fail("unlabelled site read"))
    monkeypatch.setattr(brief.answers, "report", lambda *args: pytest.fail("unlabelled smoke read"))
    out = brief.report(con, Filters("them", "unlabelled"), "us", result_set(), None, None, empty_tables())
    assert out["sides"]["defender"]["sample"]["rounds"] == 1
    assert out["sides"]["attacker"]["sites"] == out["sides"]["attacker"]["smokes"] == []
    assert (out["centres"], out["notes"]) == ({}, ["unlabelled"])


def test_team_without_rounds_has_an_empty_brief(con, monkeypatch):
    monkeypatch.setattr(brief.answers, "report", lambda *args: {"answers": []})
    out = brief.report(con, Filters("them", "ascent"), "us", result_set(), None, None, empty_tables())
    assert out["leagues"] == out["ourLeagues"] == out["fixes"] == out["checks"] == []
    for side in out["sides"].values():
        assert (side["sample"]["rounds"], side["sample"]["maps"]) == (0, 0)
        assert side["habits"] == []
        assert side["operator"] == {"rounds": 0, "held": 0, "maps": 0, "sideMaps": 0, "main": None}
    assert out["sides"]["attacker"]["sites"] == out["sides"]["attacker"]["smokes"] == []
