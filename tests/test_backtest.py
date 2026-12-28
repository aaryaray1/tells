import sys
from contextlib import nullcontext
from datetime import datetime, timedelta

import duckdb
import pandas as pd
import pytest

from tells import backtest
from tells.backtest import (
    WEIGHTS,
    bands,
    best_weight,
    by_league,
    cutoffs,
    errors,
    forecast_in_brief,
    forecast_on_screen,
    habits,
    tuning_date,
)


@pytest.fixture
def backtest_db():
    con = duckdb.connect(":memory:")
    con.execute("""
        create table player_rounds (
            series varchar, session varchar, game int, round int, player varchar,
            agent varchar, map varchar, side varchar, began timestamp, weapon varchar, event varchar, team varchar
        )
    """)
    con.execute("""
        create table casts (
            series varchar, session varchar, game int, round int, player varchar,
            ability varchar, kind varchar, x double, y double
        )
    """)
    con.execute("""
        create table positions (
            series varchar, session varchar, game int, round int, player varchar,
            t double, x double, y double
        )
    """)
    con.execute("create table round_info (series varchar, began timestamp, event varchar)")
    yield con
    con.close()


def add_round(con, player, number, day, weapon="Rifle", series=None, event="VCT", team=None):
    began = datetime(2025, 1, 1) + timedelta(days=day)
    con.execute(
        "insert into player_rounds values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [series or f"{player}-{number}", "session", 1, number, player, "Cypher", "Map", "attack", began, weapon, event, team or player],
    )
    con.execute("insert into round_info values (?, ?, ?)", [series or f"{player}-{number}", began, event])


def add_casts(con, player, number, count=1, x=100, y=100):
    con.execute(
        "insert into casts select ?, ?, ?, ?, ?, 'trapwire', 'placeable', ?, ? from range(?)",
        [f"{player}-{number}", "session", 1, number, player, x, y, count],
    )


@pytest.fixture
def utility_data(backtest_db):
    con = backtest_db
    for player, days in {
        "alpha": [0, 1, 2, 3, 4],
        "bravo": [0, 1, 3, 4],
        "charlie": [0, 3, 4],
        "delta": [0, 1, 3],
    }.items():
        for number, day in enumerate(days, 1):
            add_round(con, player, number, day)
    add_casts(con, "alpha", 1, count=201)
    add_casts(con, "alpha", 3, x=-1)
    add_casts(con, "alpha", 4)
    add_casts(con, "bravo", 1)
    add_casts(con, "charlie", 1)
    return con


def test_utility_counts_rounds_once_and_excludes_own_rounds(utility_data):
    frame = habits(utility_data, "placeable", datetime(2025, 1, 4), earlier=2, later=2)
    assert set(frame.player) == {"alpha", "bravo"}
    cell = frame[(frame.cx == 0) & (frame.cy == 0)].set_index("player")
    assert set(cell.index) == {"alpha", "bravo"}
    assert tuple(cell.loc["alpha", ["k0", "n0", "k1", "n1"]]) == (1, 3, 1, 2)
    assert tuple(cell.loc["bravo", ["k0", "n0", "k1", "n1"]]) == (1, 2, 0, 2)
    assert cell.loc["alpha", "others"] == pytest.approx(2 / 5)
    assert cell.loc["bravo", "others"] == pytest.approx(2 / 6)
    negative = frame[(frame.player == "alpha") & (frame.cx == -1) & (frame.cy == 0)].iloc[0]
    assert (negative.k0, negative.n0, negative.others) == (1, 3, 0)


def test_future_rounds_do_not_change_earlier_counts_or_baseline(utility_data):
    con = utility_data
    cut = datetime(2025, 1, 4)
    before = habits(con, "placeable", cut, earlier=2, later=2)
    add_casts(con, "alpha", 5, count=10)
    add_round(con, "bravo", 5, 5)
    add_casts(con, "bravo", 5, count=10)
    after = habits(con, "placeable", cut, earlier=2, later=2)
    keys = ["player", "agent", "map", "side", "ability", "cx", "cy"]
    columns = keys + ["k0", "n0", "others"]
    pd.testing.assert_frame_equal(
        before[columns].sort_values(keys).reset_index(drop=True),
        after[columns].sort_values(keys).reset_index(drop=True),
    )
    alpha_before = before[(before.player == "alpha") & (before.cx == 0)].iloc[0]
    alpha_after = after[(after.player == "alpha") & (after.cx == 0)].iloc[0]
    assert (alpha_before.k1, alpha_after.k1) == (1, 2)


def test_operator_positions_count_once_within_time_window(backtest_db):
    con = backtest_db
    for player in ("alpha", "bravo"):
        for number, day in enumerate((0, 1, 3, 4), 1):
            add_round(con, player, number, day, weapon="Operator")
    con.executemany(
        "insert into positions values (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ("alpha-1", "session", 1, 1, "alpha", 5, 100, 100),
            ("alpha-1", "session", 1, 1, "alpha", 20, 200, 200),
            ("alpha-2", "session", 1, 2, "alpha", 4.9, 100, 100),
            ("alpha-2", "session", 1, 2, "alpha", 20.1, 100, 100),
            ("alpha-3", "session", 1, 3, "alpha", 10, 100, 100),
            ("bravo-1", "session", 1, 1, "bravo", 10, 100, 100),
        ],
    )
    frame = habits(con, "operator", datetime(2025, 1, 4), earlier=2, later=2)
    alpha = frame[frame.player == "alpha"].iloc[0]
    assert (alpha.agent, alpha.ability, alpha.cx, alpha.cy) == ("any", "operator", 0, 0)
    assert (alpha.k0, alpha.n0, alpha.k1, alpha.n1, alpha.others) == (1, 2, 1, 2, 0.5)


def test_each_league_gets_its_own_round_start_quantile(backtest_db):
    for number, day in enumerate((0, 1, 2, 3, 4), 1):
        add_round(backtest_db, "alpha", number, day)
        add_round(backtest_db, "guest", number, day + 100, event="Game Changers NA")
    assert cutoffs(backtest_db, share=0.5) == {"VCT": datetime(2025, 1, 3), "Game Changers": datetime(2025, 4, 13)}


def test_the_tuning_date_ignores_later_matches_and_other_leagues(backtest_db):
    for number, day in enumerate((0, 1, 2, 3, 4), 1):
        add_round(backtest_db, "alpha", number, day)
    cut = datetime(2025, 1, 4)
    assert tuning_date(backtest_db, "VCT", cut, share=0.5) == datetime(2025, 1, 2)
    for number in range(20, 30):
        add_round(backtest_db, "alpha", number, 9)
        add_round(backtest_db, "guest", number, 0, event="Game Changers NA")
    assert tuning_date(backtest_db, "VCT", cut, share=0.5) == datetime(2025, 1, 2)


def test_matches_kept_for_the_test_never_reach_the_tuning(utility_data):
    inner, cut = datetime(2025, 1, 2), datetime(2025, 1, 4)
    before = habits(utility_data, "placeable", inner, earlier=1, later=1, until=cut)
    assert before.n1.max() == 2
    for number in range(20, 40):
        add_round(utility_data, "alpha", number, 6)
        add_casts(utility_data, "alpha", number)
    after = habits(utility_data, "placeable", inner, earlier=1, later=1, until=cut)
    order = ["player", "cx", "cy"]
    pd.testing.assert_frame_equal(before.sort_values(order, ignore_index=True), after.sort_values(order, ignore_index=True))


def test_the_weight_follows_what_carried_over():
    row = {"player": "p", "team": "t", "league": "VCT", "agent": "a", "map": "m", "side": "s", "ability": "x", "cx": 0, "cy": 0,
           "k0": 10, "n0": 20, "n1": 20, "others": 0.1, "peers": 30, "held": ["g"]}
    assert best_weight(pd.DataFrame([row | {"k1": 10}])) == min(WEIGHTS)
    assert best_weight(pd.DataFrame([row | {"k1": 2}])) == max(WEIGHTS)
    assert best_weight(pd.DataFrame([row | {"k1": 6}])) == 20
    assert best_weight(pd.DataFrame([row | {"k1": 6, "n1": 7}])) == 12


def test_bands_have_hand_computed_rates_and_boundaries():
    frame = pd.DataFrame([
        {"k0": 3, "n0": 10, "k1": 0, "n1": 10, "others": 0.1},
        {"k0": 5, "n0": 10, "k1": 5, "n1": 10, "others": 0.5},
        {"k0": 7, "n0": 10, "k1": 1, "n1": 10, "others": 0.3},
        {"k0": 10, "n0": 10, "k1": 10, "n1": 10, "others": 0.2},
        {"k0": 2, "n0": 10, "k1": 1, "n1": 10, "others": 0.4},
    ])
    rows = bands(frame).set_index("seen")
    assert list(rows.index) == ["30%-50%", "50%-70%", "70%-100%"]
    assert tuple(rows.loc["30%-50%"]) == pytest.approx((1, 0.3, 0, 0.1, 1))
    assert tuple(rows.loc["50%-70%"]) == pytest.approx((1, 0.5, 0.5, 0.5, 0))
    assert tuple(rows.loc["70%-100%"]) == pytest.approx((2, 0.85, 0.55, 0.25, 0))


def test_errors_have_hand_computed_weighted_losses_and_player_bootstrap():
    frame = pd.DataFrame([
        {"player": "alpha", "k0": 1, "n0": 2, "k1": 0, "n1": 2, "others": 0.25},
        {"player": "bravo", "k0": 1, "n0": 4, "k1": 2, "n1": 4, "others": 0.5},
        {"player": "excluded", "k0": 0, "n0": 2, "k1": 0, "n1": 2, "others": 0.1},
    ])
    result = errors(frame, weight=2, draws=1000, seed=7)
    assert result == pytest.approx({
        "habits": 2, "players": 2, "raw": 1 / 8, "league": 1 / 48, "blend": 113 / 1728,
        "gain": 103 / 216, "low": 5 / 18, "high": 7 / 8,
        "leagueGain": -77 / 36, "leagueLow": -15 / 4, "leagueHigh": -4 / 3,
    })


def test_errors_returns_none_for_empty_or_filtered_frame():
    frame = pd.DataFrame(columns=["player", "k0", "n0", "k1", "n1", "others"])
    assert errors(frame) is None
    frame.loc[0] = ["alpha", 0, 10, 0, 10, 0.1]
    assert errors(frame) is None


def test_future_casts_do_not_make_an_unseen_ability_eligible(backtest_db):
    con = backtest_db
    add_round(con, "alpha", 1, 0)
    add_round(con, "alpha", 2, 3)
    cut = datetime(2025, 1, 4)
    before = habits(con, "placeable", cut, earlier=1, later=1)
    add_casts(con, "alpha", 2)
    after = habits(con, "placeable", cut, earlier=1, later=1)
    assert before.empty and after.empty


def test_errors_handles_perfect_raw_forecasts():
    frame = pd.DataFrame([
        {"player": "alpha", "k0": 1, "n0": 2, "k1": 1, "n1": 2, "others": 0.25},
    ])
    result = errors(frame, draws=20, seed=7)
    assert result["raw"] == 0
    assert pd.isna(result["gain"])
    assert result["low"] == result["high"] == pytest.approx(-1)


def test_future_only_cells_are_not_selected_as_past_habits(utility_data):
    con = utility_data
    cut = datetime(2025, 1, 4)
    add_casts(con, "bravo", 1, x=2500)
    add_casts(con, "bravo", 2, x=2500)
    before = habits(con, "placeable", cut, earlier=2, later=2)
    add_casts(con, "alpha", 5, x=2500)
    after = habits(con, "placeable", cut, earlier=2, later=2)
    alpha = after[(after.player == "alpha") & (after.cx == 2)].iloc[0]
    assert alpha.others == pytest.approx(0.4)
    keys = ["player", "agent", "map", "side", "ability", "cx", "cy"]
    assert set(map(tuple, before[keys].to_numpy())) == set(map(tuple, after[keys].to_numpy()))


def test_later_rounds_from_an_earlier_match_are_not_held_out(backtest_db):
    con = backtest_db
    for number, day in enumerate((0, 1 / 1440, 2 / 1440, 3 / 1440), 1):
        add_round(con, "alpha", number, day, weapon="Operator", series="series")
    con.execute("insert into positions values ('series', 'session', 1, 1, 'alpha', 10, 100, 100)")
    frame = habits(con, "operator", datetime(2025, 1, 1, 0, 2), earlier=2, later=2)
    assert frame.empty


def test_missing_other_players_does_not_imply_zero_rate(backtest_db):
    con = backtest_db
    for number, day in enumerate((0, 1, 3, 4), 1):
        add_round(con, "alpha", number, day, weapon="Operator")
    con.execute("insert into positions values ('alpha-1', 'session', 1, 1, 'alpha', 10, 100, 100)")
    frame = habits(con, "operator", datetime(2025, 1, 4), earlier=2, later=2)
    assert pd.isna(frame.iloc[0].others)


def test_teammates_and_former_teams_follow_the_screen(utility_data):
    con = utility_data
    cut = datetime(2025, 1, 4)
    for number in (10, 11):
        add_round(con, "mate", number, 1, team="alpha")
        add_casts(con, "mate", number)
        add_round(con, "alpha", number, 1, team="old")
    frame = habits(con, "placeable", cut, earlier=2, later=2)
    alpha = frame[(frame.player == "alpha") & (frame.cx == 0)].iloc[0]
    assert (alpha.team, alpha.k0, alpha.n0, alpha.peers) == ("alpha", 1, 3, 7)
    assert alpha.others == pytest.approx(2 / 7)


def test_only_forecasts_the_screen_shows_are_scored():
    rows = [{"player": p, "team": p, "league": "VCT", "agent": "a", "map": "m", "side": "s", "ability": "t", "cx": 0, "cy": 0, "k0": k0, "n0": 10, "k1": 3,
             "n1": 10, "others": others, "peers": n, "held": ["x", "y"]}
            for p, k0, others, n in (("shown", 2, 0.1, 30), ("unseen", 0, 0.0, 30), ("usual", 2, 0.2, 30), ("few", 2, 0.1, 29))]
    frame = pd.DataFrame(rows)
    assert list(forecast_on_screen(frame).player) == ["shown"]
    result = by_league(frame)
    assert list(result) == ["VCT"]
    assert [result["VCT"][k] for k in ("habits", "players", "rounds", "series")] == [1, 1, 10, 2]


def test_the_display_limit_applies_before_later_rounds_are_known():
    row = {"player": "p", "team": "t", "league": "VCT", "agent": "a", "map": "m", "side": "s", "ability": "x", "cy": 0,
           "n0": 10, "k1": 1, "others": 0.1, "peers": 30, "held": ["g"]}
    frame = pd.DataFrame([row | {"cx": 1, "k0": 9, "n1": 0}, row | {"cx": 2, "k0": 8, "n1": 10}, row | {"cx": 3, "k0": 7, "n1": 10}])
    assert list(forecast_on_screen(frame, limit=2).cx) == [1, 2]


def test_other_leagues_never_count_as_others(utility_data):
    before = habits(utility_data, "placeable", datetime(2025, 1, 4), earlier=2, later=2)
    for number in range(20, 30):
        add_round(utility_data, "guest", number, 1, event="Game Changers NA")
        add_casts(utility_data, "guest", number)
    after = habits(utility_data, "placeable", datetime(2025, 1, 4), earlier=2, later=2)
    order = ["player", "cx", "cy"]
    pd.testing.assert_frame_equal(before.sort_values(order, ignore_index=True), after.sort_values(order, ignore_index=True))


def test_series_spanning_the_cutoff_is_in_neither_half(utility_data):
    before = habits(utility_data, "placeable", datetime(2025, 1, 4), earlier=2, later=2)
    add_round(utility_data, "alpha", 6, 2, series="span")
    add_round(utility_data, "alpha", 7, 5, series="span")
    after = habits(utility_data, "placeable", datetime(2025, 1, 4), earlier=2, later=2)
    order = ["player", "cx", "cy"]
    pd.testing.assert_frame_equal(before.sort_values(order, ignore_index=True), after.sort_values(order, ignore_index=True))


def test_draws_where_the_simple_guess_is_perfect_still_count_against_the_forecast():
    perfect = [{"player": f"p{i}", "k0": 5, "n0": 10, "k1": 5, "n1": 10, "others": 0.1} for i in range(4)]
    frame = pd.DataFrame([*perfect, {"player": "wrong", "k0": 10, "n0": 10, "k1": 1, "n1": 10, "others": 0.1}])
    result = errors(frame, weight=20)
    assert result["gain"] > 0 > result["low"]


def test_the_brief_is_scored_on_the_habits_it_would_print():
    row = {"team": "t", "league": "VCT", "agent": "a", "map": "m", "side": "s", "cx": 0, "cy": 0, "n0": 100, "others": 0.05,
           "peers": 30, "weight": 4}
    rows = [("p", "x", 90), ("p", "x", 80), ("rare", "x", 15), ("q", "x", 70), ("q", "y", 60), ("r", "x", 50)]
    frame = pd.DataFrame([row | {"player": p, "ability": a, "k0": k} for p, a, k in rows])
    assert list(forecast_in_brief(frame).k0) == [90, 70, 60]


def test_a_loss_to_an_exact_past_rate_is_still_scored():
    row = {"team": "t", "league": "VCT", "agent": "a", "map": "m", "side": "s", "ability": "x", "cx": 0, "cy": 0,
           "k0": 5, "n0": 10, "k1": 5, "n1": 10, "others": 0.1, "peers": 30}
    result = by_league(pd.DataFrame([row | {"player": f"p{i}", "held": [f"g{i}"]} for i in range(5)]))["VCT"]
    assert (result["gain"], result["players"], result["series"]) == (None, 5, 5)
    assert result["high"] < 0


def test_the_whole_check_saves_when_a_past_rate_was_exactly_right(backtest_db, monkeypatch, capsys):
    con, saved = backtest_db, {}
    for player in ("alpha", "bravo", "charlie"):
        for number in range(1, 41):
            add_round(con, player, number, number)
            if player == "alpha":
                add_casts(con, player, number)
    con.execute("alter table round_info add column map varchar default 'Map'")
    monkeypatch.setattr(backtest, "connect", lambda: nullcontext(con))
    monkeypatch.setattr(backtest, "save", lambda con, name, result: saved.update(result))
    monkeypatch.setattr(sys, "argv", ["backtest"])
    monkeypatch.setattr(backtest, "MIN_MAP_ROUNDS", 60)
    backtest.main()
    assert saved["brief"]["placeable"]["VCT"]["gain"] is None
    assert saved["kinds"]["placeable"]["VCT"]["raw"] == 0
    assert "'gain': None" in capsys.readouterr().out
    monkeypatch.setattr(backtest, "MIN_MAP_ROUNDS", 200)
    backtest.main()
    assert saved["brief"]["placeable"] == saved["kinds"]["placeable"] == {}
