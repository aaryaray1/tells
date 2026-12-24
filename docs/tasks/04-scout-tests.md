# Task 04: tests for the scouting engine and the maps

Create `tests/test_scout.py` and `tests/test_maps.py`. Change nothing else.

Read `AGENTS.md`, `tells/scout.py`, `tells/maps.py`, `tells/habits.py` and the table definitions in `tells/store.py`.
Use an in-memory DuckDB with small made-up tables. Never open `.cache/` or real match data.

Work out each expected number by hand. Try to break these claims:

1. A habit's `hits` equals the number of rows `evidence` returns for the same player, agent, side, ability and cell.
2. Two casts from one spot in one round count as one round.
3. `others` leaves out the scouted team and uses only the same agent, side and map.
4. Every filter in `Filters` narrows the sample, the habits, the heat and the weapon profile alike.
5. Forward for a defender means ground attackers walk in the first 20 seconds. For an attacker it means the reverse.
6. The three phases split at exactly 20 and 40 seconds.
7. `carry` counts rounds where the team has the weapon, and maps where more than one player starts a round with it.
8. A map outline keeps holes, drops specks, and lines up with the positions it came from.

If the code breaks a claim, keep the test, mark it `xfail(strict=True)` with a one-line reason, and list it in your summary.
Finish with `python -m pytest -q` and `python -m ruff check .`. Do not commit.
