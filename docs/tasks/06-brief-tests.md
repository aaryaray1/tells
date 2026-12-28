# Task 06: tests for the match brief and the launcher

Create `tests/test_brief.py` and `tests/test_main.py`. Change nothing else.

Read `AGENTS.md`, `tells/brief.py`, `tells/__main__.py`, `tells/results.py`, `tells/scout.py`, `tells/sites.py`, `tells/answers.py` and `tells/mirror.py`.
Use small made-up tables and hand-written test results. Never open `.cache/` or real match data, and never start a real server or a real build: replace `run`, `connect`, `uvicorn.run` and the paths.

The brief promises coaches that a forecast is printed only if it passed its check in that team's league. Try to break these claims:

1. A habit is printed only when its own kind held in its own league. One league passing never lets another league's habits through.
2. A missing, empty or partial test result means "untested", never "held", and never crashes.
3. A test with `low` exactly 0, or with `blend` equal to `league`, does not count as held.
4. A map missing from the site test counts as untested for site reads, even when the league as a whole passed.
5. First smoke reads that go against this team's own record never appear.
6. A fix appears only when we are worse than our peers and the weakness lasts in our league. At most three appear, the largest gap first.
7. The Operator line covers every map, only the chosen side, and stays empty below the minimum number of rounds. A player who holds it on two agents is one player.
8. A map with no labelled sites still gives a brief, without site or smoke reads. A team with no rounds gives an empty brief.
9. Every count in the brief comes with its rounds and maps.
10. The launcher builds the database only when it is missing or out of date, runs only the checks that are stale, and stops with a clear message when a step fails, the match data is missing or the screens aren't built.

If the code breaks a claim, keep the test, mark it `xfail(strict=True)` with a one-line reason, and list it in your summary.
Finish with `python -m pytest -q tests/test_brief.py tests/test_main.py` and `python -m ruff check .`. Do not commit.
