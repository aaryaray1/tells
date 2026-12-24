# Task 03: tests for the database and the backtest

**For:** Junie. Follow `AGENTS.md`.

## Why
Every claim Tells makes to a coach rests on `tells/store.py` and `tells/backtest.py`. They have no tests. Try to prove them wrong.

## Files you may change
- `tests/test_store.py` (new)
- `tests/test_backtest.py` (new)

Do not edit `tells/`. If you find a bug, write the test that shows it, mark it `xfail` with a one-line reason, and report it.

## Build
1. `test_store.py`: write tiny synthetic Parquet and CSV inputs to `tmp_path` and call `build(con, tables_dir, data_dir)`. Invent every ID and name. Check that:
   - invalid sessions are left out of every table
   - a series with two sessions doesn't duplicate rounds
   - `opponent`, `won` and `composition` are right for both teams, and `composition` is the same for all five teammates
   - a cast whose ability isn't in the catalogue is kept, with a null kind
2. `test_backtest.py`: create small `player_rounds`, `casts`, `positions` and `round_info` tables in an in-memory DuckDB. Check that:
   - rounds at or after the cutoff never affect `k0`, `n0` or `others`
   - two casts from one cell in one round count once
   - `others` leaves out the player's own rounds
   - setups with too few rounds on either side are left out
   - `bands` and `errors` give hand-computed values, and `errors` returns `None` for an empty frame

The utility query only keeps abilities with 200 or more cast rows, so generate enough rows.

## Done when
- `python -m pytest -q` and `python -m ruff check .` pass, and the whole suite stays under 20 seconds.
- Your report lists every bug or doubtful behaviour you found, even small ones.
