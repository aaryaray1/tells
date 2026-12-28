import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial

import duckdb
import pytest
from fastapi.testclient import TestClient

from tells import api, results

TEAM = "Alpha%' OR 1=1 --"
PLAYER = "p'_%"
NAME = "O'Brien 100%"
AGENT = "Cy'pher%"
PATCH = "1%'--"
COMPOSITION = "Cy'pher%, X"
UNLABELLED = "made-up-map"
KEY = "series varchar, session bigint, game varchar, round bigint"
BASE = {"team": TEAM, "map": "ascent"}
FILTERS = BASE | {"side": "attacker", "player": PLAYER, "agent": AGENT,
                  "patch": PATCH, "composition": COMPOSITION}
ROUTES = ["choices", "sample", "utility", "operator", "sites", "mirror", "answers", "evidence"]


class SavedFile:
    def __init__(self, files, name):
        self.files = files
        self.name = name

    def exists(self):
        return self.name in self.files

    def read_text(self, encoding):
        return json.dumps(self.files[self.name])


class SavedResults:
    def __init__(self):
        self.files = {}

    def __truediv__(self, name):
        return SavedFile(self.files, name)


def clear_caches():
    for value in vars(api).values():
        if callable(getattr(value, "cache_clear", None)):
            value.cache_clear()


@pytest.fixture
def client(monkeypatch):
    clear_caches()
    with duckdb.connect(":memory:") as con:
        con.execute("""create table matches(series varchar, session bigint, game varchar, map varchar,
                       min_x double, min_y double, max_x double, max_y double)""")
        con.execute(f"""create table round_info({KEY}, map varchar, patch varchar, began timestamptz,
                       event varchar, attack varchar, defense varchar, winner varchar, win_type varchar,
                       length double, plant_t double, plant_x double, plant_y double)""")
        con.execute(f"""create table player_rounds({KEY}, player varchar, name varchar, team varchar,
                       side varchar, agent varchar, weapon varchar, armor varchar, loadout varchar,
                       x double, y double, map varchar, patch varchar, began timestamptz, event varchar,
                       opponent varchar, won boolean, composition varchar)""")
        con.execute(f"""create table casts({KEY}, player varchar, ability varchar, kind varchar,
                       t double, x double, y double, vx double, vy double)""")
        con.execute(f"create table positions({KEY}, player varchar, t double, x double, y double)")
        con.execute(f"create table kills({KEY}, t double, kind varchar, killer varchar, victim varchar, vx double, vy double)")
        con.execute(f"create table revives({KEY}, player varchar, t double)")
        con.execute(f"create table charges({KEY}, player varchar, ability varchar, held int)")
        con.execute("create table teams(team varchar, name varchar)")
        con.execute("create table build_info(generation varchar)")
        con.execute("insert into build_info values ('synthetic-build')")
        con.execute("insert into teams values (?, 'Alpha'), ('peer', 'Peer')", [TEAM])
        con.execute("insert into matches values ('s',1,'g','ascent',-3000,-8000,7000,-6000),"
                    " ('u',1,'g',?,-100,-100,100,100)", [UNLABELLED])
        for series, map_name in (("s", "ascent"), ("u", UNLABELLED)):
            con.execute("""insert into round_info
                        select ?, 1, 'g', i, ?, ?, timestamptz '2026-01-01', 'VCT',
                               ?, 'peer', ?, 'win', 80, null, null, null from range(1, 201) t(i)""",
                        [series, map_name, PATCH, TEAM, TEAM])
        con.execute("update round_info set plant_t = 40, plant_x = 6154, plant_y = -6626 "
                    "where series = 's' and round in (1, 3)")
        con.execute("update round_info set plant_t = 40, plant_x = -2344, plant_y = -7549 "
                    "where series = 's' and round = 2")
        for series, number, player, name, team, weapon, x, y in (
            ("s", 1, PLAYER, NAME, TEAM, "Operator", 6154, -6626),
            ("s", 2, PLAYER, NAME, TEAM, "Rifle", -2344, -7549),
            ("s", 3, "peer-player", "Peer", "peer", "Rifle", 6154, -6626),
            ("u", 1, PLAYER, NAME, TEAM, "Operator", 10, 10),
        ):
            key = [series, 1, "g", number, player]
            map_name = "ascent" if series == "s" else UNLABELLED
            con.execute("insert into player_rounds values (?,?,?,?,?,?,?,?,?,?,null,null,?,?,?,?,?,?,?,true,?)",
                        [*key, name, team, "attacker", AGENT, weapon, x, y, map_name, PATCH,
                         "2026-01-01", "VCT", "peer", COMPOSITION])
            con.execute("insert into positions values (?,?,?,?,?,5,?,?)", [*key, x, y])
        for number, player, t in ((1, PLAYER, 5), (1, PLAYER, 7), (2, PLAYER, 5), (3, "peer-player", 5)):
            con.execute("insert into casts values ('s',1,'g',?,?,'trapwire','placeable',?,100,100,1,0)",
                        [number, player, t])
        con.execute("insert into casts values ('s',1,'g',1,?,'dark-cover','smoke',10,100,100,1,0)", [PLAYER])
        con.execute("insert into kills values ('s',1,'g',1,12,'kill','opponent',?,100,100)", [PLAYER])
        con.execute("insert into charges values ('s',1,'g',1,?,'paranoia',1)", [PLAYER])
        saved = SavedResults()
        monkeypatch.setattr(api, "connect", lambda: con)
        monkeypatch.setattr(api, "current", partial(results.current, folder=saved))
        with TestClient(api.app, raise_server_exceptions=False) as test_client:
            yield test_client, con, saved
        clear_caches()


def params(route, **changes):
    extra = {"answers": {"us": "peer"}, "evidence": {"ability": "trapwire", "cx": 0, "cy": 0}}
    return BASE | extra.get(route, {}) | changes


def valid_json(response):
    def reject_constant(value):
        raise ValueError(f"Invalid JSON constant: {value}")

    def finite_float(value):
        number = float(value)
        assert math.isfinite(number), f"Non-finite JSON number: {value}"
        return number

    return json.loads(response.content, parse_constant=reject_constant, parse_float=finite_float)


def get(client, route, **changes):
    response = client.get(f"/api/{route}", params=params(route, **changes))
    assert response.status_code == 200, response.text
    return valid_json(response)


@pytest.mark.parametrize("route", ["maps", *ROUTES])
def test_unknown_map_is_404(client, route):
    test_client, _, _ = client
    response = (test_client.get("/api/maps/not-a-map") if route == "maps" else
                test_client.get(f"/api/{route}", params=params(route, map="not-a-map")))
    assert response.status_code == 404, response.text
    assert valid_json(response)["detail"] == "Unknown map"


@pytest.mark.parametrize(("route", "changes"), [
    ("utility", {"kind": "made-up"}), ("operator", {"weapon": "made-up"}),
    *[(route, {"side": "spectator"}) for route in ROUTES],
])
def test_invalid_kind_weapon_and_side_are_422(client, route, changes):
    response = client[0].get(f"/api/{route}", params=params(route, **changes))
    assert response.status_code == 422, response.text
    valid_json(response)


@pytest.mark.parametrize("route", ROUTES)
def test_team_without_rounds_has_zero_sample(client, route):
    result = get(client[0], route, team="nobody")
    if route == "choices":
        assert result == {"player": [], "agent": [], "patch": [], "composition": []}
    elif route == "evidence":
        assert result == []
    else:
        assert result["sample"] == {"rounds": 0, "maps": 0, "first": None, "last": None}


@pytest.mark.parametrize("route", ["sites", "answers"])
def test_unlabelled_sites_are_404(client, route):
    response = client[0].get(f"/api/{route}", params=params(route, map=UNLABELLED))
    assert response.status_code == 404, response.text
    assert valid_json(response)["detail"] == "This map's sites aren't labelled yet"


@pytest.mark.parametrize("route", ["choices", "sample", "utility", "operator", "mirror", "evidence"])
def test_unlabelled_map_works_on_other_routes(client, route):
    result = get(client[0], route, map=UNLABELLED)
    if route in ("sample", "utility", "operator", "mirror"):
        assert result["sample"]["rounds"] == 1


def test_map_and_options_are_valid_json(client):
    test_client, _, _ = client
    options = test_client.get("/api/options")
    assert options.status_code == 200
    assert valid_json(options)["maps"] == [{"map": "ascent", "rounds": 200},
                                           {"map": UNLABELLED, "rounds": 200}]
    for name in ("ascent", UNLABELLED):
        response = test_client.get(f"/api/maps/{name}")
        assert response.status_code == 200, response.text
        assert valid_json(response)["map"] == name


def test_populated_tabs_have_hand_counted_samples(client):
    test_client, _, _ = client
    assert get(test_client, "sample")["sample"] == {
        "rounds": 2, "maps": 1, "first": "2026-01-01", "last": "2026-01-01"}
    operator = get(test_client, "operator")
    assert operator["carry"] == {"rounds": 2, "held": 1, "games": 1, "shared_games": 0}
    sites = get(test_client, "sites")
    assert (sites["planted"], sites["readable"], sites["mix"]) == (
        2, 2, [{"site": "A", "rounds": 1}, {"site": "B", "rounds": 1}])
    mirror = get(test_client, "mirror")
    assert [(m["metric"], m["here"]["hits"], m["here"]["chances"]) for m in mirror["metrics"]] == [
        ("untraded", 1, 1), ("early", 1, 1), ("unused", 1, 1)]
    assert get(test_client, "answers")["answers"] == []


def test_labelled_map_without_plants_still_returns_a_zero_readable_sample(client):
    test_client, con, _ = client
    con.execute("update round_info set plant_t = null, plant_x = null, plant_y = null")
    result = get(test_client, "sites")
    assert (result["sample"]["rounds"], result["planted"], result["readable"]) == (2, 0, 0)
    assert result["mix"] == [{"site": "A", "rounds": 0}, {"site": "B", "rounds": 0}]


def test_habit_hits_match_evidence_rounds_with_identical_filters(client):
    test_client, _, _ = client
    chosen = FILTERS | {"ability": "trapwire"}
    utility = get(test_client, "utility", **(chosen | {"least": 1}))
    assert len(utility["findings"]) == 1
    finding = utility["findings"][0]
    assert (finding["player"], finding["name"], finding["hits"], finding["rounds"], finding["maps"],
            finding["cell"], finding["league"]) == (PLAYER, NAME, 2, 2, 1, [0, 0], "VCT")
    evidence = get(test_client, "evidence", **(chosen | {"cx": 0, "cy": 0, "league": finding["league"]}))
    assert len(evidence) == finding["hits"]
    assert {(row["series"], row["session"], row["game"], row["round"]) for row in evidence} == {
        ("s", 1, "g", 1), ("s", 1, "g", 2)}
    assert get(test_client, "evidence", **(chosen | {"cx": 0, "cy": 0, "league": "Game Changers"})) == []


@pytest.mark.parametrize(("route", "name"), [
    ("utility", "habits"), ("sites", "sites"), ("mirror", "mirror"), ("answers", "answers"),
])
def test_missing_and_stale_saved_results_are_untested(client, route, name):
    test_client, con, saved = client
    assert get(test_client, route)["test"] is None
    filename = results.FILES[name][0]
    saved.files[filename] = {"version": results.version(con, name), "marker": "matched"} | {part: {} for part in results.PARTS[name]}
    assert get(test_client, route)["test"]["marker"] == "matched"
    con.execute("update build_info set generation = 'different-build'")
    assert get(test_client, route)["test"] is None


@pytest.mark.parametrize("column", ["team", "player", "agent", "patch", "composition"])
def test_special_characters_in_filters_are_literal(client, column):
    test_client, _, _ = client
    assert get(test_client, "sample", **FILTERS)["sample"]["rounds"] == 2
    assert get(test_client, "sample", **(FILTERS | {column: "%' OR 1=1 --"}))["sample"]["rounds"] == 0
    assert get(test_client, "utility", **(FILTERS | {column: "%' OR 1=1 --", "least": 1}))["findings"] == []


def test_special_player_name_and_ability_filter_are_literal(client):
    test_client, _, _ = client
    choices = get(test_client, "choices", **FILTERS)
    assert choices["player"] == [{"id": PLAYER, "name": NAME, "rounds": 2}]
    assert get(test_client, "utility", **(FILTERS | {"ability": "%' OR 1=1 --", "least": 1}))["findings"] == []
    assert get(test_client, "evidence", **(FILTERS | {"ability": "%' OR 1=1 --", "cx": 0, "cy": 0})) == []


def test_utility_with_missing_cast_coordinate_still_returns_json(client):
    test_client, con, _ = client
    con.execute("update casts set y = null where ability = 'trapwire'")
    result = get(test_client, "utility", **(FILTERS | {"least": 1}))
    assert result["sample"]["rounds"] == 2


def test_mirror_with_missing_death_coordinate_still_returns_json(client):
    test_client, con, _ = client
    con.execute("update kills set vy = null")
    result = get(test_client, "mirror")
    assert result["sample"]["rounds"] == 2


def test_browsers_recheck_the_page_but_may_keep_its_scripts(client):
    test_client, _, _ = client
    assert test_client.get("/api/options").headers["cache-control"] == "no-cache"
    assert "cache-control" not in test_client.get("/assets/missing.js").headers


def test_heavy_work_runs_once_when_requests_arrive_together():
    calls = []

    @api.shared(4)
    def heavy(name):
        calls.append(name)
        time.sleep(0.05)
        return name

    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(heavy, ["lotus"] * 8)) == ["lotus"] * 8
    assert calls == ["lotus"]
    heavy.cache_clear()
    heavy("lotus")
    assert calls == ["lotus", "lotus"]
