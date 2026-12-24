from dataclasses import FrozenInstanceError

import pytest

from tells.habits import Habit, expected_rate, rank, wilson


@pytest.mark.parametrize(
    ("hits", "rounds", "interval"),
    [
        (0, 0, (0.0, 1.0)),
        (0, 10, (0.0, 0.2775328)),
        (5, 10, (0.2365931, 0.7634069)),
        (10, 10, (0.7224672, 1.0)),
    ],
)
def test_wilson_intervals(hits, rounds, interval):
    assert wilson(hits, rounds) == pytest.approx(interval, abs=1e-7)


def test_expected_rate_uses_the_specified_prior():
    assert expected_rate(6, 10, 0.25) == pytest.approx(9 / 22)
    assert expected_rate(6, 10, 0.25, weight=2) == pytest.approx(6.5 / 12)
    assert expected_rate(6, 10, 0.25, weight=0) == pytest.approx(0.6)
    assert expected_rate(0, 0, 0.25) == pytest.approx(0.25)


def test_larger_sample_moves_expected_closer_to_observed_rate():
    small = expected_rate(6, 10, 0.25)
    large = expected_rate(60, 100, 0.25)
    assert 0.25 < small < large < 0.6
    assert abs(large - 0.6) < abs(small - 0.6)


@pytest.mark.parametrize(("hits", "rounds"), [(-1, 10), (11, 10), (0, -1), (-1, -1)])
def test_invalid_hit_and_round_counts(hits, rounds):
    with pytest.raises(ValueError):
        wilson(hits, rounds)
    with pytest.raises(ValueError):
        expected_rate(hits, rounds, 0.5)
    with pytest.raises(ValueError):
        Habit(hits, rounds, 1, 0.5)


@pytest.mark.parametrize("league_rate", [-0.01, 1.01, float("nan")])
def test_invalid_league_rates(league_rate):
    with pytest.raises(ValueError):
        expected_rate(5, 10, league_rate)
    with pytest.raises(ValueError):
        Habit(5, 10, 1, league_rate)


def test_invalid_weight_and_undefined_zero_denominator():
    with pytest.raises(ValueError):
        expected_rate(5, 10, 0.5, weight=-1)
    with pytest.raises(ValueError):
        expected_rate(0, 0, 0.5, weight=0)


def test_habit_properties_and_immutability():
    habit = Habit(6, 10, 2, 0.25)
    assert habit.matches == 2
    assert habit.rate == pytest.approx(0.6)
    assert habit.interval == wilson(6, 10)
    assert habit.expected == pytest.approx(9 / 22)
    assert habit.edge == pytest.approx(9 / 22 - 0.25)
    with pytest.raises(FrozenInstanceError):
        habit.hits = 7


def test_zero_round_habit():
    habit = Habit(0, 0, 0, 0.25)
    assert habit.rate == 0.0
    assert habit.interval == (0.0, 1.0)
    assert habit.expected == pytest.approx(0.25)
    assert habit.edge == pytest.approx(0.0)


def test_rank_filters_and_sorts_by_edge_then_rounds():
    high_edge = Habit(10, 10, 1, 0.0)
    tied_small = Habit(5, 10, 1, 0.5)
    tied_large = Habit(10, 20, 2, 0.5)
    below_minimum = Habit(9, 9, 1, 0.0)
    negative_edge = Habit(0, 10, 1, 0.5)
    habits = [tied_small, below_minimum, negative_edge, tied_large, high_edge]
    assert rank(habits) == [high_edge, tied_large, tied_small, negative_edge]
    assert rank(iter(habits), min_rounds=20) == [tied_large]
    assert rank([], min_rounds=0) == []