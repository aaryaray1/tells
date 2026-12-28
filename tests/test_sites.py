import duckdb
import numpy as np
import pandas as pd
import pytest

from tells import backtest, sites
from tells.scout import Filters

CENTRES = {"A": (0, 0), "B": (1000, 0)}


def spots_of(xs, number=1):
    return pd.DataFrame([{"series": "s", "session": 1, "game": "1", "round": number, "player": str(i), "x": x, "y": 0}
                         for i, x in enumerate(xs)])


def no_casts():
    return spots_of([0]).iloc[:0]


def test_lean_follows_most_attackers():
    row = sites.early_shape(spots_of([0, 100, 200, 900, 1000]), no_casts(), CENTRES).iloc[0]
    assert (row.lean, row.lean_count, row.near_B, row.casts_A) == ("A", 3, 2, 0)


def test_tied_lean_goes_to_the_closer_group():
    row = sites.early_shape(spots_of([400, 1000]), no_casts(), CENTRES).iloc[0]
    assert row.lean == "B"


def rounds_of(*groups):
    return pd.DataFrame([{"team": t, "lean": lean, "site": s, "series": t, "session": 1, "game": str(i % 2)}
                         for t, lean, s, n in groups for i in range(n)])


def test_share_table_separates_the_team_from_everyone_else():
    table = sites.share_table(rounds_of(("x", "A", "A", 3), ("x", "A", "B", 1), ("y", "A", "B", 4), ("x", "B", "B", 9)),
                              ["A", "B"], "x", "A")
    assert (table["rounds"], table["othersRounds"]) == (4, 4)
    assert [(s["hits"], s["others"]) for s in table["sites"]] == [(3, 0), (1, 1)]
    assert table["sites"][0]["expected"] == pytest.approx(3 / 16)
    assert (table["maps"], table["othersMaps"], table["sites"][1]["othersHits"]) == (2, 2, 4)


def test_share_table_without_peers_gives_no_forecast():
    table = sites.share_table(rounds_of(("x", "A", "A", 1)), ["A", "B"], "x", "A")
    assert [(s["others"], s["expected"]) for s in table["sites"]] == [(None, None)] * 2


def test_split_drops_series_that_span_the_cutoff():
    days = pd.to_datetime(["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04"])
    rounds = pd.DataFrame({"series": ["old", "span", "new"], "series_began": days[[0, 1, 2]], "series_ended": days[[0, 3, 3]]})
    train, test = sites.split(rounds, days[2])
    assert (list(train.series), list(test.series)) == (["old"], ["new"])


def test_squared_error_is_zero_only_when_certain_and_right():
    assert sites.squared_error({"A": 1, "B": 0}, "A") == 0
    assert sites.squared_error({"A": 1, "B": 0}, "B") == 2


def test_gain_interval_weights_rounds_not_series():
    right = pd.DataFrame({"a": [True, True, True, False], "b": [False, False, False, False]})
    result = sites.gain_interval(right, ["s", "s", "s", "t"], "a", "b", draws=200)
    assert result["gain"] == 0.75
    assert (result["low"], result["high"]) == (0, 1)


def test_heat_counts_a_round_once_per_cell():
    spots = pd.concat([spots_of([10, 20, 900]), spots_of([30], 2)], ignore_index=True).assign(site="A")
    cells = {(c["cx"], c["cy"]): c["rounds"] for c in sites.heat_cells(spots, ["A", "B"], 250)["A"]}
    assert cells == {(0, 0): 2, (3, 0): 1}


def database():
    con = duckdb.connect()
    con.execute("""create table round_info(series varchar, session bigint, game varchar, round bigint, map varchar,
                   attack varchar, began timestamptz, plant_t double, plant_x double, plant_y double,
                   event varchar default 'VCT')""")
    con.execute("""create table player_rounds(series varchar, session bigint, game varchar, round bigint, player varchar,
                   team varchar, side varchar, map varchar, agent varchar, patch varchar, composition varchar,
                   began timestamptz, event varchar)""")
    con.execute("""create table positions(series varchar, session bigint, game varchar, round bigint, player varchar,
                   t double, x double, y double)""")
    con.execute("""create table casts(series varchar, session bigint, game varchar, round bigint, player varchar,
                   t double, x double, y double)""")
    con.execute("create table kills(series varchar, session bigint, game varchar, round bigint, t double, victim varchar)")
    ax, ay = sites.SITES["ascent"]["A"]
    bx, by = sites.SITES["ascent"]["B"]
    for number, (team, plant_t, px, py) in enumerate(
        [("x", 30, ax, ay), ("x", 14, ax, ay), ("x", None, None, None), ("y", 40, bx, by)], start=1
    ):
        key = ("s", 1, "1", number)
        con.execute("insert into round_info values (?,?,?,?,'ascent',?,'2026-01-01',?,?,?,'VCT')", (*key, team, plant_t, px, py))
        for player, side, squad in ((f"{team}1", "attacker", team), ("d1", "defender", "d")):
            con.execute("insert into player_rounds values (?,?,?,?,?,?,?,'ascent','sova','1','sova','2026-01-01','VCT')",
                        (*key, player, squad, side))
        con.execute("insert into positions values (?,?,?,?,?,9,?,?), (?,?,?,?,?,11,?,?), (?,?,?,?,'d1',5,?,?)",
                    (*key, f"{team}1", ax, ay, *key, f"{team}1", bx, by, *key, bx, by))
    return con


def test_early_reads_ignore_defenders_late_moves_and_early_plants():
    rounds, spots = sites.early_reads(database(), "ascent")
    assert sorted(rounds["round"]) == [1, 4]
    assert set(rounds.lean) == {"A"}
    assert dict(zip(rounds["round"], rounds.site, strict=True)) == {1: "A", 4: "B"}
    assert not (spots.player == "d1").any()


@pytest.mark.parametrize(("died", "kept"), [(9.5, [4]), (8, [1, 4]), (10.5, [1, 4])])
def test_dead_attackers_are_left_out_unless_seen_again(died, kept):
    con = database()
    con.execute("insert into kills values ('s', 1, '1', 1, ?, 'x1')", (died,))
    rounds, spots = sites.early_reads(con, "ascent")
    assert sorted(rounds["round"]) == kept
    assert (1 in set(spots["round"])) == (1 in kept)


def test_casts_use_the_last_position_known_when_thrown():
    con = database()
    bx, by = sites.SITES["ascent"]["B"]
    con.execute("insert into casts values ('s',1,'1',1,'x1',9.8,?,?), ('s',1,'1',4,'y1',2,?,?)", (bx, by, bx, by))
    rounds, _ = sites.early_reads(con, "ascent")
    rounds = rounds.set_index("round")
    assert (rounds.casts_A[1], rounds.casts_B[1]) == (1, 0)
    assert (rounds.casts_A[4], rounds.casts_B[4]) == (0, 0)


def test_series_dates_cover_maps_and_rounds_without_a_plant():
    con = database()
    con.execute("insert into round_info values ('s',1,'2',1,'bind','x','2026-03-01',null,null,null,'VCT')")
    rounds, _ = sites.early_reads(con, "ascent")
    assert set(rounds.series_ended.dt.strftime("%m")) == {"03"}


def test_plants_without_a_known_spot_still_count_as_planted():
    con = database()
    con.execute("update round_info set plant_x = null, plant_y = null where round = 1")
    reads = sites.site_reads(con, Filters("x", "ascent"), sites.early_reads(con, "ascent"))
    assert (reads["planted"], reads["readable"]) == (1, 0)


def test_run_without_enough_rounds_reports_no_league():
    assert sites.run(database())["leagues"] == {}


@pytest.mark.parametrize(("hits", "site"), [
    ((20, 10, 0), "A"), ((15, 14, 1), "A"), ((14, 13, 3), None), ((15, 15, 0), None), ((29, 0, 0), None),
])
def test_a_site_is_named_only_when_other_teams_settle_it(hits, site):
    table = {"othersRounds": sum(hits), "sites": [{"site": s, "othersHits": n} for s, n in zip("ABC", hits, strict=True)]}
    assert sites.call(table) == site


def test_only_calls_the_brief_would_make_count_towards_its_check():
    rows = [{"called": True, "general": i > 0, "league": False, "series": f"a{i}", "map": "ascent"} for i in range(6)]
    rows += [{"called": False, "general": True, "league": False, "series": f"b{i}", "map": "bind"} for i in range(9)]
    found = sites.over_usual(pd.DataFrame(rows))
    assert (found["rounds"], found["series"], found["right"], found["usual"]) == (6, 6, 5, 0)
    assert found["gain"] == pytest.approx(5 / 6)
    assert found["maps"] == {"ascent": 6}
    assert sites.over_usual(pd.DataFrame(rows[6:])) is None


def test_run_scores_each_league_after_its_own_date(monkeypatch):
    con = duckdb.connect()
    con.execute("create table seed as select range as i, 'g' || range as series, 1 as session, '1' as game, 1 as round from range(60)")
    con.execute("""create table round_info as select series, session, game, round, 'ascent' as map, if(i % 4 < 2, 'x', 'y') as attack,
                   timestamptz '2026-01-01' + to_days(i::int) as began, 30.0 as plant_t, if(i % 2 = 0, $ax, $bx) as plant_x,
                   if(i % 2 = 0, $ay, $by) as plant_y, if(i < 30, 'VCT Americas', 'Game Changers NA') as event from seed""",
                dict(zip(("ax", "ay", "bx", "by"), (*sites.SITES["ascent"]["A"], *sites.SITES["ascent"]["B"]), strict=True)))
    con.execute("""create table player_rounds as select series, session, game, round, 'x1' as player, attack as team,
                   'attacker' as side, map, began from round_info""")
    con.execute("""create table positions as select series, session, game, round, 'x1' as player, 9.0 as t,
                   plant_x as x, plant_y as y from round_info""")
    con.execute("create table casts as select *, 'x1' as player, 5.0 as t, 0.0 as x, 0.0 as y from seed where i < 0")
    con.execute("create table kills as select *, 5.0 as t, 'x1' as victim from seed where i < 0")
    monkeypatch.setattr(sites, "MIN_TRAIN", 20)
    monkeypatch.setattr(sites, "MIN_PEERS", 5)
    monkeypatch.setattr(backtest, "MIN_MAP_ROUNDS", 20)
    result = sites.run(con)
    assert result["cutoffs"] == {"Game Changers": "2026-02-20", "VCT": "2026-01-21"}
    for league, rounds in (("Game Changers", 10), ("VCT", 10)):
        test = result["leagues"][league]
        assert test["overall"]["leagues"] == test["maps"]["ascent"]["leagues"] == [league]
        assert test["overall"]["correct"]["lean"] == test["overall"]["rounds"] == rounds
        assert test["generalOverLeague"]["maps"] == {"ascent": rounds}
    monkeypatch.setattr(backtest, "MIN_MAP_ROUNDS", 60)
    hidden = sites.run(con)["leagues"]["VCT"]
    assert (hidden["overall"]["rounds"], hidden["generalOverLeague"]) == (10, None)


def test_the_usual_site_counts_plants_without_readable_positions(monkeypatch):
    con = database()
    con.execute("delete from positions")
    assert len(sites.late_plants(con, "ascent")) > 0
    assert sites.early_reads(con, "ascent")[0].empty
    train = pd.DataFrame({"series": range(20), "session": 1, "game": "1", "team": ["x", "y"] * 10, "lean": ["A", "B"] * 10, "site": ["A", "A", "B"] * 6 + ["A", "A"], "mean_A": range(20)})
    known = pd.DataFrame({"team": ["x"] * 30, "site": ["B"] * 30})
    picks = sites.forecast(train, train, ["A", "B"], pd.concat([train, known]))
    assert set(picks.league) == {"B"}


def test_a_team_new_to_the_map_is_not_scored_as_a_brief_call(monkeypatch):
    monkeypatch.setattr(sites, "MIN_TRAIN", 20)
    monkeypatch.setattr(sites, "MIN_PEERS", 5)
    day = pd.Timestamp("2026-01-01", tz="UTC")
    rows = [{"series": f"s{i}", "session": 1, "game": "1", "round": 1, "team": "new" if i >= 45 else "old", "circuit": "VCT",
             "site": "AB"[i % 2], "lean": "AB"[i % 2], "mean_A": i % 2, "series_began": day + pd.Timedelta(days=i),
             "series_ended": day + pd.Timedelta(days=i)} for i in range(50)]
    test = sites.run_league({"ascent": pd.DataFrame(rows)}, {"ascent": pd.DataFrame(rows)}, "VCT", day + pd.Timedelta(days=40), {("ascent", "other"), ("ascent", "old")})
    assert (test["overall"]["rounds"], test["generalOverLeague"]) == (10, None)
    rows = [r | {"team": "peer"} if i < 20 else r for i, r in enumerate(rows)]
    test = sites.run_league({"ascent": pd.DataFrame(rows)}, {"ascent": pd.DataFrame(rows)}, "VCT", day + pd.Timedelta(days=40), {("ascent", "old")})
    assert test["generalOverLeague"]["rounds"] == 5


def test_site_reads_report_every_attack_round_and_respect_filters():
    con = database()
    early = sites.early_reads(con, "ascent")
    reads = sites.site_reads(con, Filters("x", "ascent"), early)
    assert (reads["sample"]["rounds"], reads["planted"]) == (3, 1)
    assert reads["leans"][0]["othersRounds"] == 1
    assert len(reads["heat"]["A"]) == 1
    empty = sites.site_reads(con, Filters("x", "ascent", patch="9"), early)
    assert (empty["sample"]["rounds"], empty["planted"]) == (0, 0)


def test_forecast_never_reads_the_later_sites():
    rng = np.random.default_rng(0)
    frame = pd.DataFrame({"team": rng.choice(["x", "y"], 80), "lean": rng.choice(["A", "B"], 80)})
    frame = frame.assign(site=frame.lean, series="s", session=1, game="1")
    frame["mean_A"] = (frame.lean == "B").astype(float)
    train, test = frame[:60], frame[60:]
    first = sites.forecast(train, test, ["A", "B"], train)
    flipped = sites.forecast(train, test.assign(site=test.site.map({"A": "B", "B": "A"})), ["A", "B"], train)
    assert (first.model == test.lean).all()
    pd.testing.assert_frame_equal(first[list(sites.FORECASTS)], flipped[list(sites.FORECASTS)])
