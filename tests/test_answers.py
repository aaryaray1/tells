import duckdb
import pandas as pd
import pytest

from tells import answers
from tells.scout import Filters
from tells.sites import SITES

KEY = "series varchar, session bigint, game varchar, round bigint"
A, B = SITES["ascent"]["A"], SITES["ascent"]["B"]


@pytest.fixture
def con():
    with duckdb.connect() as con:
        con.execute(f"""create table round_info({KEY}, map varchar, defense varchar, winner varchar, event varchar,
                        began timestamptz, plant_t double, plant_x double, plant_y double)""")
        con.execute(f"""create table player_rounds({KEY}, player varchar, name varchar, team varchar, side varchar, agent varchar,
                        patch varchar, composition varchar, map varchar, began timestamptz)""")
        con.execute(f"create table casts({KEY}, player varchar, ability varchar, kind varchar, t double, x double, y double)")
        con.execute(f"create table positions({KEY}, player varchar, t double, x double, y double)")
        con.execute(f"create table kills({KEY}, t double, victim varchar)")
        con.execute("create table teams(team varchar, name varchar)")
        yield con


def add_round(con, series, *, site=A, at_a=2, smoke=10, plant=40, held=True, attack="them", event="VCT", day="2026-01-01"):
    key = [series, 1, "1", 1]
    con.execute("insert into round_info values (?,?,?,?,'ascent','us',?,?,?,?,?,?)",
                [*key, "us" if held else attack, event, day, plant if site else None, *(site or (None, None))])
    for i in range(5):
        for side, team in (("attacker", attack), ("defender", "us")):
            player = f"{team}{i}"
            con.execute("insert into player_rounds values (?,?,?,?,?,?,?,?,'omen','1','omen','ascent',?)",
                        [*key, player, player, team, side, day])
            spot = B if side == "attacker" or i >= at_a else A
            con.execute("insert into positions values (?,?,?,?,?,5,?,?)", [*key, player, *spot])
    con.execute("insert into casts values (?,?,?,?,?,'dark-cover','smoke',?,100,100)", [*key, f"{attack}0", smoke])


def test_only_the_first_live_attacking_smoke_well_before_the_plant_counts(con):
    add_round(con, "s")
    con.execute("insert into casts values ('s',1,'1',1,'them1','cove','smoke',-3,5,5), ('s',1,'1',1,'us0','cove','smoke',2,5,5),"
                " ('s',1,'1',1,'them1','cove','smoke',20,5,5)")
    add_round(con, "late", smoke=36)
    smokes = answers.load(con)
    assert list(zip(smokes.series, smokes.ability, smokes.t, smokes.site, strict=True)) == [("s", "dark-cover", 10, "A")]


def test_defenders_are_counted_after_the_smoke_and_only_with_everyone_alive(con):
    add_round(con, "s", at_a=2)
    con.execute("insert into positions values ('s',1,'1',1,'us4',17,?,?), ('s',1,'1',1,'us3',19,?,?)", [*A, *A])
    row = answers.load(con).iloc[0]
    assert (row.at_A, row.at_B, row.full) == (3, 2, True)
    con.execute("insert into kills values ('s',1,'1',1,17.5,'us4')")
    row = answers.load(con).iloc[0]
    assert (row.at_A, row.full) == (2, False)


def test_tied_smokes_always_give_the_same_first_one(con):
    add_round(con, "s")
    con.execute("insert into casts values ('s',1,'1',1,'them0','dark-cover','smoke',10,50,900), ('s',1,'1',1,'them0','dark-cover','smoke',10,50,100)")
    row = answers.load(con).iloc[0]
    assert (row.x, row.y) == (50, 100)


def smokes(*groups):
    rows = [{"league": league, "map": "ascent", "ability": "cove", "cx": cx, "cy": 0, "team": team, "site": site, "series": f"{team}{cx}{i}"}
            for league, cx, team, site, n in groups for i in range(n)]
    return pd.DataFrame(rows)


@pytest.mark.parametrize(("groups", "found"), [
    ([("VCT", 1, "x", "A", 7), ("VCT", 1, "y", "B", 3)], ["A"]),
    ([("VCT", 1, "x", "A", 6), ("VCT", 1, "y", "B", 4)], []),
    ([("VCT", 1, "x", "A", 9)], []),
    ([("VCT", 1, "x", "A", 5), ("Game Changers", 1, "x", "A", 5)], []),
    ([("VCT", 1, "x", "A", 9), ("VCT", 1, "y", None, 9)], []),
])
def test_a_call_needs_enough_plants_at_one_site_in_one_league(groups, found):
    assert list(answers.calls(smokes(*groups)).call) == found


def test_a_team_that_goes_elsewhere_is_marked():
    rows = smokes(("VCT", 1, "x", "A", 30), ("VCT", 1, "odd", "B", 5), ("VCT", 1, "few", "B", 4))
    assert list(answers.breakers(rows, answers.calls(rows)).team) == ["odd"]


def test_readiness_splits_rounds_by_defenders_at_the_called_site():
    rows = pd.DataFrame({"series": "s", "session": 1, "game": "1", "round": range(6), "full": [True] * 5 + [False],
                         "there": [1.0, 2, 3, 3, 4, 2], "held": [False, True, True, False, False, True]})
    result = answers.readiness(rows)
    assert {k: (v["rounds"], v["held"]) for k, v in result.items()} == {"few": (1, 0), "ready": (3, 2), "many": (1, 0)}


def test_the_ready_gap_ignores_differences_between_maps():
    rows = pd.DataFrame([{"series": f"{name}{i}", "league": "VCT", "map": name, "full": True, "there": there, "held": held}
                         for name, held in (("easy", True), ("hard", False)) for i in range(5)
                         for there in ((2, 2, 1) if name == "easy" else (2, 1, 1))])
    assert answers.ready_gap(rows)["gain"] == pytest.approx(0)


def test_run_makes_calls_from_earlier_matches_only(con):
    for i in range(12):
        add_round(con, f"early{i}", day=f"2026-01-{i + 1:02}")
    for i in range(4):
        add_round(con, f"later{i}", site=B if i else A, at_a=2 if i else 0, held=i > 0, day=f"2026-03-0{i + 1}", event="VCT")
    result = answers.run(answers.load(con), pd.Timestamp("2026-02-01", tz="UTC"))["leagues"]["VCT"]
    assert (result["planted"], result["right"], result["plantedSeries"]) == (4, 1, 4)
    assert (result["readiness"]["ready"]["held"], result["readiness"]["few"]["rounds"]) == (3, 1)


def test_report_separates_the_opponent_from_others_and_from_us(con):
    for i in range(7):
        add_round(con, f"o{i}", attack="other")
    for i in range(4):
        add_round(con, f"t{i}", held=i < 3)
    add_round(con, "none", site=None)
    result = answers.report(con, answers.load(con), Filters("them", "ascent"), "us")
    found = result["answers"][0]
    assert (found["call"], found["theirs"]["rounds"], found["theirs"]["planted"], found["theirs"]["right"]) == ("A", 5, 4, 4)
    assert (found["others"]["planted"], found["warning"], len(found["evidence"])) == (7, 30, 5)
    assert (found["ours"]["ready"]["rounds"], found["ours"]["ready"]["held"]) == (12, 11)
    assert (result["sample"]["rounds"], result["league"]["ready"]["rounds"]) == (5, 0)
    empty = answers.report(con, answers.load(con), Filters("them", "ascent", player="them3"), "us")
    assert empty["answers"] == [] and empty["sample"]["rounds"] == 5
