# Task 07: try to break the made-up season

Create `tests/test_demo_claims.py`. Change nothing else.

Read `AGENTS.md`, `tells/demo.py`, `tells/known_answers.py`, `tells/__main__.py` (`demo`), `tells/api.py` (`all_options`) and `tests/test_demo.py`.
Never open `.cache/` or real match data, and never start a real server. Build small seasons with `Season(seed, meetings=1)` in a temporary folder, once per module.

The demo is shown to judges, so try to break these claims:

1. The same seed always gives the same tables, not only the same teams.
2. Two players or teams never share an id, and no name appears in two leagues.
3. Every round has five players a side, and the sides swap after half the rounds.
4. A plant lies nearest the site the attack went to, and never comes after the round ends.
5. Nobody casts, moves or kills after dying, and nobody is killed twice in a round.
6. Every cast is made by a player whose agent has that ability, and never more often than the charges they started with.
7. Flash habits change at the test date. Trap and recon habits don't.
8. A database without the `made_up` table is never labelled as made up, and one with it always is.
9. An outdated or half-written demo database is replaced, not served.
10. `known_answers.score` counts "untested" as neither found nor fooled, and a pattern that holds on only some maps doesn't count as held.

If the code breaks a claim, keep the test, mark it `xfail(strict=True)` with a one-line reason, and list it in your summary.
Finish with `python -m pytest -q tests/test_demo_claims.py` and `python -m ruff check .`. Do not commit.
