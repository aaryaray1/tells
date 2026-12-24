# Task 02: habit statistics

**For:** Junie. Follow `AGENTS.md`.

## Why
A raw rate like "57% of rounds" overstates what a player does in the next match. In our prototype, habits seen in 50-70% of earlier rounds happened in 46% of later ones. We show coaches an expected rate that leans towards what other players do when the sample is small.

## Files you may change
- `tells/habits.py` (new)
- `tests/test_habits.py` (new)

## Build
Pure functions, standard library only.

1. `wilson(hits, rounds) -> tuple[float, float]`: 95% Wilson score interval, clamped to 0..1. Zero rounds returns `(0.0, 1.0)`.
2. `expected_rate(hits, rounds, league_rate, weight=12.0) -> float`: `(hits + weight * league_rate) / (rounds + weight)`.
3. `Habit`, a frozen dataclass: `hits`, `rounds`, `matches`, `league_rate`, with properties `rate`, `interval`, `expected` and `edge` (`expected - league_rate`). `rate` is `0.0` with zero rounds.
4. `rank(habits, min_rounds=10) -> list`: drops habits with fewer rounds than `min_rounds`, sorts by `edge` descending, then `rounds` descending.

Raise `ValueError` when `hits` is negative or above `rounds`, when `league_rate` is outside 0..1, or when `weight` is negative.

## Done when
- Tests check hand-computed values, zero rounds, every invalid input, that a bigger sample moves `expected` closer to `rate`, and that ties sort by rounds.
- If a number in this spec is wrong, say so in your report instead of fitting the test to it.
- `python -m pytest -q` and `python -m ruff check .` pass.
