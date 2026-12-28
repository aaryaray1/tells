import duckdb
import pandas as pd
import pytest

from tells import answers, backtest
from tells.scout import Filters
from tells.sites import SITES

KEY = "series varchar, session bigint, game varchar, round bigint"
A, B = SITES["ascent"]["A"], SITES["ascent"]["B"]
CUT = pd.Timestamp("2026-02-01", tz="UTC")


@pytest.fixture
def con():
    with duckdb.connect() as con:
        con.execute(f"""create table round_info({KEY}, map varchar, defense varchar, winner varchar, event varchar,
                        began timestamptz, length double, plant_t double, plant_x double, plant_y double)""")
        con.execute(f"""create table player_rounds({KEY}, player varchar, name varchar, team varchar, side varchar, agent varchar,
                        patch varchar, composition varchar, map varchar, began timestamptz, event varchar, x double, y double)""")
        con.execute(f"create table casts({KEY}, player varchar, ability varchar, kind varchar, t double, x double, y double)")
        con.execute(f"create table positions({KEY}, player varchar, t double, x double, y double)")
        con.execute(f"create table kills({KEY}, t double, victim varchar)")
        con.execute(f"create table revives({KEY}, player varchar, t double)")
        con.execute("create table teams(team varchar, name varchar)")
        yield con


def add_round(con, series, *, site=A, at_a=2, smoke=10, plant=40, length=80, held=True, attack="them", event="VCT",
              day="2026-01-01", caster=0):
    key = [series, 1, "1", 1]
    con.execute("insert into round_info values (?,?,?,?,'ascent','us',?,?,?,?,?,?,?)",
                [*key, "us" if held else attack, event, day, length, plant if site else None, *(site or (None, None))])
    for i in range(5):
        for side, team in (("attacker", attack), ("defender", "us")):
            player = f"{team}{i}"
            spot = B if side == "attacker" or i >= at_a else A
            con.execute("insert into player_rounds values (?,?,?,?,?,?,?,?,'omen','1','omen','ascent',?,?,?,?)",
                        [*key, player, player, team, side, day, event, *spot])
            con.execute("insert into positions values (?,?,?,?,?,5,?,?)", [*key, player, *spot])
    con.execute("insert into casts values (?,?,?,?,?,'dark-cover','smoke',?,100,100)", [*key, f"{attack}{caster}", smoke])


def test_only_the_first_live_attacking_smoke_before_the_plant_counts(con):
    add_round(con, "s")
    con.execute("insert into casts values ('s',1,'1',1,'them1','cove','smoke',-3,5,5), ('s',1,'1',1,'us0','cove','smoke',2,5,5),"
                " ('s',1,'1',1,'them1','cove','smoke',20,5,5)")
    add_round(con, "close", smoke=38)
    add_round(con, "after", smoke=41)
    smokes = answers.load(con).set_index("series")
    assert set(smokes.index) == {"s", "close"}
    assert (smokes.ability["s"], smokes.t["s"], smokes.site["s"]) == ("dark-cover", 10, "A")
    assert (smokes.full["s"], smokes.full["close"]) == (True, False)


def test_a_smoke_is_placed_where_the_caster_was_last_seen_before_it(con):
    add_round(con, "s")
    con.execute("insert into positions values ('s',1,'1',1,'them0',9,3000,2000), ('s',1,'1',1,'them0',10.5,9000,9000)")
    add_round(con, "still", smoke=3)
    smokes = answers.load(con).set_index("series")
    assert (smokes.x["s"], smokes.y["s"]) == (3000, 2000)
    assert (smokes.x["still"], smokes.y["still"]) == B


def test_defenders_are_counted_at_the_cast_and_after_it_with_everyone_alive(con):
    add_round(con, "s", at_a=2)
    con.execute("insert into positions values ('s',1,'1',1,'us4',17,?,?), ('s',1,'1',1,'us3',19,?,?)", [*A, *A])
    row = answers.load(con).iloc[0]
    assert (row.before_A, row.after_A, row.after_B, row.full) == (2, 3, 2, True)
    con.execute("insert into kills values ('s',1,'1',1,17.5,'us4')")
    row = answers.load(con).iloc[0]
    assert (row.after_A, row.full) == (2, False)


def test_a_round_that_ended_before_the_count_is_not_compared(con):
    add_round(con, "s", site=None, length=17)
    assert not answers.load(con).full.iloc[0]


def test_a_smoke_cast_after_the_round_ended_is_left_out(con):
    add_round(con, "s", site=None, smoke=44, length=41)
    assert answers.load(con).empty


def test_a_dead_caster_cannot_be_spotted_unless_revived(con):
    for series in ("dead", "revived", "later"):
        add_round(con, series)
    con.execute("insert into kills values ('dead',1,'1',1,8,'them0'), ('revived',1,'1',1,8,'them0'), ('later',1,'1',1,12,'them0')")
    con.execute("insert into revives values ('revived',1,'1',1,'them0',9), ('dead',1,'1',1,'them0',11)")
    assert set(answers.load(con).series) == {"later", "revived"}


def test_half_a_coordinate_pair_names_no_site_and_breaks_nothing(con):
    add_round(con, "plant")
    add_round(con, "caster")
    con.execute("update round_info set plant_y = null where series = 'plant'")
    con.execute("update positions set y = null where series = 'caster' and player = 'them0'")
    con.execute("update player_rounds set y = null where series = 'caster' and player = 'them0'")
    smokes = answers.load(con)
    assert list(smokes.series) == ["plant"]
    assert (smokes.site.notna().sum(), smokes.plant_t.notna().sum()) == (0, 1)
    assert list(answers.usual_sites(con, CUT)) == ["A"]


def smokes(*groups):
    rows = [{"league": league, "map": "ascent", "ability": "cove", "cx": cx, "cy": 0, "team": team, "site": site, "call": "A"}
            for league, cx, team, site, n in groups for _ in range(n)]
    return pd.DataFrame(rows)


@pytest.mark.parametrize(("groups", "found"), [
    ([("VCT", 1, "x", "A", 7), ("VCT", 1, "y", "B", 3)], ["A"]),
    ([("VCT", 1, "x", "A", 6), ("VCT", 1, "y", "B", 4)], []),
    ([("VCT", 1, "x", "A", 9)], []),
    ([("VCT", 1, "x", "A", 5), ("Game Changers", 1, "x", "A", 5)], []),
    ([("VCT", 1, "x", "A", 9), ("VCT", 1, "y", None, 9)], []),
])
def test_a_call_needs_enough_plants_at_one_site_in_one_league(groups, found):
    assert list(answers.calls(smokes(*groups).drop(columns="call")).call) == found


def test_a_call_is_trusted_only_for_teams_seen_enough_that_follow_it():
    rows = smokes(("VCT", 1, "x", "A", 3), ("VCT", 1, "rare", "A", 2), ("VCT", 1, "odd", "B", 5), ("VCT", 1, "few", "B", 4))
    assert list(answers.trusted(rows).team) == ["few", "x"]


def standing(*groups):
    rows = [{"series": f"{name}{before}{there}{i}", "session": 1, "game": "1", "round": 1, "league": "VCT", "map": name, "full": True,
             "before": float(before), "there": float(there), "held": i < held}
            for name, before, there, held, n in groups for i in range(n)]
    return pd.DataFrame(rows)


def test_rounds_split_by_setup_and_by_whether_help_arrived():
    rows = standing(("m", 0, 1, 1, 3), ("m", 1, 2, 2, 4), ("m", 3, 3, 1, 2), ("m", 4, 4, 0, 1))
    short = lambda split: {k: (v["held"], v["rounds"]) for k, v in split.items()}
    assert short(answers.readiness(rows)) == {"few": (1, 3), "ready": (3, 6), "many": (0, 1)}
    assert short(answers.movement(rows)) == {"joined": (2, 4), "stayed": (1, 3)}


def test_the_gap_is_measured_inside_each_map():
    same = standing(("easy", 2, 2, 20, 20), ("easy", 0, 0, 5, 5), ("hard", 2, 2, 0, 5), ("hard", 0, 0, 0, 20))
    assert answers.ready_gap(same)["gain"] == pytest.approx(0)
    full = standing(("one", 2, 2, 20, 20), ("one", 0, 0, 0, 2), ("two", 2, 2, 2, 2), ("two", 0, 0, 0, 20))
    assert answers.ready_gap(full)["gain"] == pytest.approx(1)
    assert answers.ready_gap(standing(("one", 2, 2, 5, 5), ("two", 0, 0, 5, 5))) is None


def test_a_spot_needs_rounds_on_both_sides_before_it_backs_a_setup():
    assert answers.backed(standing(("m", 2, 2, 19, 20), ("m", 0, 0, 1, 20)))
    assert not answers.backed(standing(("m", 2, 2, 20, 20), ("m", 0, 0, 0, 9)))
    assert not answers.backed(standing(("m", 2, 2, 10, 20), ("m", 0, 0, 10, 20)))


def test_one_series_on_each_side_is_not_enough_evidence():
    rows = standing(("m", 2, 2, 10, 10), ("m", 0, 0, 0, 10))
    assert answers.backed(rows)
    rows["series"] = rows.series.str[:3]
    assert rows.series.nunique() == 2
    assert not answers.backed(rows)
    assert answers.ready_gap(rows) is None


def test_the_gap_counts_only_maps_with_both_groups():
    gap = answers.ready_gap(standing(("both", 2, 2, 4, 6), ("both", 0, 0, 2, 7), ("alone", 0, 0, 1, 9)))
    assert (gap["chosen"]["rounds"], gap["rest"]["rounds"]) == (6, 7)


def test_run_scores_only_calls_the_tab_would_have_shown(con, monkeypatch):
    monkeypatch.setattr(backtest, "MIN_MAP_ROUNDS", 30)
    for i in range(12):
        add_round(con, f"early{i}", day=f"2026-01-{i + 1:02}")
    for i in range(20):
        add_round(con, f"dry{i}", site=B, attack="dry", day="2026-01-05")
    con.execute("delete from casts where series like 'dry%'")
    for i in range(4):
        add_round(con, f"later{i}", site=B if i else A, at_a=2 if i else 0, held=i > 0, plant=40 if i else 25, day=f"2026-03-0{i + 1}")
        add_round(con, f"new{i}", attack="new", day=f"2026-03-0{i + 1}")
    con.execute("update round_info set plant_x = null, plant_y = null where series = 'later3'")
    result = answers.run(con, answers.load(con), {"VCT": CUT})["leagues"]["VCT"]
    assert (result["rounds"], result["planted"]) == (4, 4)
    assert result["all"] == {"known": 3, "series": 3, "right": 1, "usual": 2}
    assert (result["early"]["known"], result["early"]["right"]) == (2, 0)
    assert (result["readiness"]["ready"]["held"], result["readiness"]["few"]["rounds"]) == (3, 1)
    monkeypatch.setattr(backtest, "MIN_MAP_ROUNDS", 33)
    assert answers.run(con, answers.load(con), {"VCT": CUT})["leagues"] == {}


def test_report_separates_the_opponent_from_others_and_from_us(con):
    for i in range(7):
        add_round(con, f"o{i}", attack="other")
    for i in range(4):
        add_round(con, f"t{i}", held=i < 3)
    add_round(con, "none", site=None)
    result = answers.report(con, answers.load(con), Filters("them", "ascent"), "us")
    found = result["answers"][0]
    assert (found["call"], found["theirs"]["rounds"], found["theirs"]["planted"], found["theirs"]["right"]) == ("A", 5, 4, 4)
    assert (found["others"]["known"], found["warning"], len(found["evidence"]), found["backed"]) == (7, 30, 5, False)
    assert (found["ours"]["ready"]["rounds"], found["ours"]["ready"]["held"], found["spot"]["ready"]["rounds"]) == (12, 11, 0)
    assert (result["sample"]["rounds"], result["league"]["ready"]["rounds"]) == (5, 0)


def test_a_player_without_smokes_keeps_the_league(con):
    add_round(con, "s", event="Game Changers NA")
    empty = answers.report(con, answers.load(con), Filters("them", "ascent", player="them3"), "us")
    assert (empty["answers"], empty["sample"]["rounds"], empty["leagues"]) == ([], 1, ["Game Changers"])


def test_a_filtered_read_still_shows_the_plants_it_rests_on(con):
    for i in range(20):
        add_round(con, f"a{i}")
    for i in range(3):
        add_round(con, f"b{i}", site=B, caster=1)
    found = answers.report(con, answers.load(con), Filters("them", "ascent", player="them1"), "us")["answers"][0]
    assert (found["theirs"]["right"], found["theirs"]["known"]) == (0, 3)
    assert (found["basis"]["right"], found["basis"]["known"]) == (20, 23)


def test_a_filter_can_reveal_that_a_player_breaks_the_pattern(con):
    for i in range(20):
        add_round(con, f"a{i}")
    for i in range(5):
        add_round(con, f"b{i}", site=B, caster=1)
    smokes = answers.load(con)
    assert [a["breaks"] for a in answers.report(con, smokes, Filters("them", "ascent"), "us")["answers"]] == [False]
    assert [a["breaks"] for a in answers.report(con, smokes, Filters("them", "ascent", player="them1"), "us")["answers"]] == [True]


def test_the_brief_prints_each_teams_two_most_used_spots_per_map():
    def spot(cx, rounds, site="A", place="ascent"):
        return [{"league": "VCT", "map": place, "ability": "x", "cx": cx, "cy": 0, "team": "t", "call": "A", "site": site}] * rounds

    rows = pd.DataFrame(spot(1, 5) + spot(2, 9) + spot(3, 7) + spot(4, 20, "B") + spot(5, 4, place="bind"))
    assert sorted(zip(*[answers.printed(rows)[c] for c in ("map", "cx")], strict=True)) == [("ascent", 2), ("ascent", 3), ("bind", 5)]
