# Task 05: tests for the web API

Create `tests/test_api.py`. Change nothing else.

Read `AGENTS.md`, `tells/api.py`, `tells/scout.py`, `tells/sites.py`, `tells/answers.py`, `tells/mirror.py`, `tells/results.py` and the table definitions in `tells/store.py`.
Use FastAPI's `TestClient` with an in-memory DuckDB of small made-up tables. If `TestClient` needs a package that isn't installed, call the route functions and dependencies directly and say so in your summary. Never open `.cache/` or real match data. Clear every `lru_cache` in `tells/api.py` before and after each test.

Work out each expected answer by hand. Try to break these claims:

1. An unknown map answers 404 on every route that takes a map, and never 500.
2. An unknown kind of utility or weapon, and a side other than attacker or defender, answers 422.
3. A team with no rounds answers 200 with a sample of zero on every tab, and never 500.
4. A map with no labelled sites answers 404 on `/api/sites` and `/api/answers`, and still works on the other routes.
5. The rounds `/api/evidence` returns match the `hits` of the habit from `/api/utility` with the same filters.
6. `test` is empty when no saved result matches the database, so a screen can say it is untested.
7. Player names and filters holding quotes, percent signs or SQL are treated as plain text.
8. Every answer is valid JSON, with no NaN or infinity.

If the code breaks a claim, keep the test, mark it `xfail(strict=True)` with a one-line reason, and list it in your summary.
Finish with `python -m pytest -q tests/test_api.py` and `python -m ruff check .`. Do not commit.
