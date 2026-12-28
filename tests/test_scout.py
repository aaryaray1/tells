from dataclasses import replace
from datetime import datetime

import duckdb
import pytest

from tells.backtest import forecast_on_screen, habits
from tells.scout import MAX_FINDINGS, Filters, carry, evidence, operator, utility


@pytest.fixture
def db():
    with duckdb.connect(":memory:") as con:
        con.execute("""
            create table player_rounds (
                series varchar, session varchar, game int, round int, player varchar,
                name varchar, team varchar, side varchar, agent varchar, weapon varchar,
                map varchar, patch varchar, began timestamp, event varchar, opponent varchar,
                won boolean, composition varchar
            )
        """)
        con.execute("""
            create table casts (
                series varchar, session varchar, game int, round int, player varchar,
                ability varchar, kind varchar, t double, x double, y double, vx double, vy double
            )
        """)
        con.execute("""
            create table positions (
                series varchar, session varchar, game int, round int, player varchar,
                t double, x double, y double
            )
        """)
        con.execute("create table teams (team varchar, name varchar)")
        con.execute("insert into teams values ('B', 'Team B')")
        yield con


def add_round(con, number, *, player="p", team="A", side="defender", agent="Cypher",
              weapon="Operator", map_name="Map", patch="1", composition="Cypher",
              series="series", session="session", game=1, event="Event"):
    key = (series, session, game, number, player)
    con.execute("insert into player_rounds values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [*key, player, team, side, agent, weapon, map_name, patch, "2026-01-01",
                 event, "B", True, composition])
    return key


def add_cast(con, key, *, ability="trapwire", x=100, y=100, t=5):
    con.execute("insert into casts values (?, ?, ?, ?, ?, ?, 'placeable', ?, ?, ?, 1, 0)",
                [*key, ability, t, x, y])


def add_position(con, key, t, x=100, y=100):
    con.execute("insert into positions values (?, ?, ?, ?, ?, ?, ?, ?)", [*key, t, x, y])


def test_habit_hits_match_evidence_for_each_player_agent_side_ability_and_cell(db):
    first = add_round(db, 1)
    second = add_round(db, 2)
    other_session = add_round(db, 1, session="second")
    other_side = add_round(db, 3, side="attacker")
    other_agent = add_round(db, 4, agent="Killjoy")
    other_player = add_round(db, 5, player="q")
    for key in (first, second, other_session, other_side, other_agent, other_player):
        add_cast(db, key)
    add_cast(db, first, t=7)
    add_cast(db, first, ability="cyber-cage")
    add_cast(db, first, x=-1)
    filters = Filters("A", "Map")
    findings = utility(db, filters, least=1)["findings"]
    actual = {(f["player"], f["agent"], f["side"], f["ability"], f["cell"]): f["hits"]
              for f in findings}
    assert actual == {
        ("p", "Cypher", "defender", "trapwire", (0, 0)): 3,
        ("p", "Cypher", "defender", "trapwire", (-1, 0)): 1,
        ("p", "Cypher", "defender", "cyber-cage", (0, 0)): 1,
        ("p", "Cypher", "attacker", "trapwire", (0, 0)): 1,
        ("p", "Killjoy", "defender", "trapwire", (0, 0)): 1,
        ("q", "Cypher", "defender", "trapwire", (0, 0)): 1,
    }
    for (player, agent, side, ability, cell), hits in actual.items():
        scoped = replace(filters, player=player, agent=agent, side=side)
        assert len(evidence(db, scoped, ability, cell)) == hits
    assert sorted(row["time"] for row in evidence(
        db, replace(filters, player="p", agent="Cypher", side="defender"), "trapwire", (0, 0)
    )) == [5, 5, 5]
    heat = utility(db, replace(filters, player="p", agent="Cypher", side="defender"),
                   ability="trapwire", least=1)["heat"]
    assert {(row["cx"], row["cy"]): row["rounds"] for row in heat} == {(0, 0): 3, (-1, 0): 1}


def test_evidence_default_contains_every_habit_hit(db):
    for number in range(1, 62):
        add_cast(db, add_round(db, number))
    filters = Filters("A", "Map", side="defender", player="p", agent="Cypher")
    finding = utility(db, filters, least=1)["findings"][0]
    assert finding["hits"] == 61
    assert len(evidence(db, filters, "trapwire", (0, 0))) == finding["hits"]


def test_others_excludes_own_team_and_other_agents_sides_and_maps(db):
    add_cast(db, add_round(db, 1))
    add_cast(db, add_round(db, 2, player="teammate"))
    for number in (10, 11, 12):
        key = add_round(db, number, player="peer", team="B")
        if number != 12:
            add_cast(db, key)
        if number == 10:
            add_cast(db, key, t=7)
    for number, changes in enumerate(({"agent": "Killjoy"}, {"side": "attacker"}, {"map_name": "Other"},
                                 {"event": "Game Changers NA"}), 20):
        for offset in range(3):
            add_cast(db, add_round(db, number * 10 + offset, player=f"decoy{number}", team="B", **changes))
    finding = utility(db, Filters("A", "Map", player="p"), least=1, least_peers=3)["findings"][0]
    assert (finding["hits"], finding["rounds"], finding["maps"]) == (1, 1, 1)
    assert finding["peers"] == {"hits": 2, "rounds": 3, "maps": 1}
    assert finding["others"] == pytest.approx(2 / 3)
    assert finding["expected"] == pytest.approx((1 + 12 * (2 / 3)) / 13)


def test_a_team_in_two_leagues_is_compared_within_each(db):
    gc = {"event": "Game Changers NA", "series": "gc"}
    add_cast(db, add_round(db, 1))
    add_cast(db, add_round(db, 1, **gc))
    add_cast(db, add_round(db, 2, player="peer", team="B", **gc))
    result = utility(db, Filters("A", "Map"), least=1, least_peers=1)
    found = {f["league"]: (f["rounds"], f["others"]) for f in result["findings"]}
    assert found == {"VCT": (1, None), "Game Changers": (1, 1)}
    assert (result["leagues"], result["uncompared"]) == (["Game Changers", "VCT"], 1)
    rows = evidence(db, Filters("A", "Map"), "trapwire", (0, 0), "VCT")
    assert [r["series"] for r in rows] == ["series"]


def test_ties_at_the_limit_pick_the_same_habits_as_the_backtest(db):
    for n in range(10):
        key = add_round(db, n)
        for cell in range(MAX_FINDINGS + 5):
            add_cast(db, key, x=cell * 1000 + 100)
    for n in range(30):
        add_round(db, n, player="q", team="B", series="other")
    db.execute("create table round_info as select distinct series, began from player_rounds")
    listed = {f["cell"] for f in utility(db, Filters("A", "Map", "defender"))["findings"]}
    scored = forecast_on_screen(habits(db, "placeable", datetime(2027, 1, 1), later=0))
    assert len(listed) == MAX_FINDINGS
    assert listed == set(zip(scored.cx, scored.cy, strict=True))


def test_too_few_peers_give_no_forecast(db):
    add_cast(db, add_round(db, 1))
    add_cast(db, add_round(db, 2, player="peer", team="B"))
    result = utility(db, Filters("A", "Map"), least=1, least_peers=2)
    assert [result["findings"][0][k] for k in ("others", "expected", "edge")] == [None, None, None]
    assert (result["findings"][0]["hits"], result["uncompared"]) == (1, 1)


@pytest.mark.parametrize("column", ["team", "map_name", "side", "player", "agent", "patch", "composition"])
def test_each_filter_scopes_sample_findings_heat_and_weapon_profile(db, column):
    target = add_round(db, 1)
    decoy = add_round(db, 2, **{column: {
        "team": "B", "map_name": "Other", "side": "attacker", "player": "q",
        "agent": "Killjoy", "patch": "2", "composition": "Other",
    }[column]})
    add_cast(db, target)
    add_cast(db, decoy, x=2100)
    add_position(db, target, 5)
    add_position(db, decoy, 5, x=2100)
    filters = Filters("A", "Map", side="defender", player="p", agent="Cypher", patch="1",
                      composition="Cypher")
    if column not in ("team", "map_name"):
        broad = replace(filters, **{column: None})
        assert utility(db, broad, least=1)["sample"]["rounds"] == 2
    result = utility(db, filters, least=1)
    assert result["sample"]["rounds"] == 1
    assert [(f["player"], f["hits"], f["rounds"], f["cell"]) for f in result["findings"]] == [
        ("p", 1, 1, (0, 0))
    ]
    assert result["heat"] == [{"cx": 0, "cy": 0, "rounds": 1}]
    profile = operator(db, filters)
    assert profile["sample"]["rounds"] == 1
    assert [(h["player"], h["rounds"]) for h in profile["holders"]] == [("p", 1)]
    assert profile["heat"] == [{"phase": 0, "cx": 0, "cy": 0, "rounds": 1}]
    assert profile["phases"] == [{"player": "p", "side": "defender", "phase": 0,
                                  "rounds": 1, "maps": 1, "forward": 0}]
    assert profile["carry"] == {"rounds": 1, "held": 1, "games": 1, "shared_games": 0}


def test_forward_is_opponent_early_territory_and_requires_two_observations(db):
    attack_ground = add_round(db, 1, player="attack-ground", team="B", side="attacker", weapon="Rifle")
    defense_ground = add_round(db, 2, player="defense-ground", team="B", side="defender", weapon="Rifle")
    sparse_ground = add_round(db, 3, player="sparse-ground", team="B", side="attacker", weapon="Rifle")
    for i in range(50):
        add_position(db, attack_ground, 0 if i == 0 else 20, x=100)
        add_position(db, defense_ground, 10, x=1100)
        if i < 49:
            add_position(db, sparse_ground, 10, x=2100)
    for number, player, side, x, observations in (
        (10, "df", "defender", 100, 2), (11, "db", "defender", 1100, 2),
        (12, "af", "attacker", 1100, 2), (13, "ab", "attacker", 100, 2),
        (14, "sparse", "defender", 2100, 2), (15, "once", "defender", 100, 1),
    ):
        key = add_round(db, number, player=player, side=side)
        for i in range(observations):
            add_position(db, key, 25 + i, x=x)
    phases = operator(db, Filters("A", "Map"))["phases"]
    assert {p["player"]: (p["phase"], p["rounds"], p["forward"]) for p in phases} == {
        "df": (1, 1, 1), "db": (1, 1, 0), "af": (1, 1, 1),
        "ab": (1, 1, 0), "sparse": (1, 1, 0), "once": (1, 1, 0),
    }


def test_phases_split_at_20_and_40_seconds_and_stop_at_140(db):
    key = add_round(db, 1)
    for t, x in [(-0.1, -1000), (0, 0), (19.999, 1000), (20, 2000),
                 (39.999, 3000), (40, 4000), (140, 5000), (140.001, 6000)]:
        add_position(db, key, t, x=x, y=0)
    result = operator(db, Filters("A", "Map"), size=1000)
    assert result["phaseBounds"] == ((0, 20), (20, 40), (40, 140))
    assert {(h["phase"], h["cx"], h["rounds"]) for h in result["heat"]} == {
        (0, 0, 1), (0, 1, 1), (1, 2, 1), (1, 3, 1), (2, 4, 1), (2, 5, 1),
    }
    assert [(p["phase"], p["rounds"]) for p in result["phases"]] == [(0, 1), (1, 1), (2, 1)]


def test_carry_counts_team_rounds_and_maps_with_different_holders(db):
    add_round(db, 1, player="p")
    add_round(db, 1, player="q", weapon="Rifle")
    add_round(db, 2, player="p", weapon="Rifle")
    add_round(db, 2, player="q")
    add_round(db, 3, player="p", weapon="Rifle")
    add_round(db, 1, player="p", game=2)
    add_round(db, 2, player="p", game=2)
    add_round(db, 1, player="q", game=3, weapon="Rifle")
    add_round(db, 1, player="opponent", team="B")
    assert carry(db, Filters("A", "Map"), "Operator") == {
        "rounds": 6, "held": 4, "games": 2, "shared_games": 1,
    }


def test_carry_recognizes_two_holders_in_one_round(db):
    add_round(db, 1, player="p")
    add_round(db, 1, player="q")
    assert carry(db, Filters("A", "Map"), "Operator") == {
        "rounds": 1, "held": 1, "games": 1, "shared_games": 1,
    }