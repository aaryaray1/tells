# How AI tools built Tells

Facts only, drawn from [BUILD_LOG.md](BUILD_LOG.md). Aarya set the goal and the rules. AI agents wrote the code.

## Who did what

| Tool | Job |
|---|---|
| **Claude Code** | Design, data extraction, statistics, screens, putting the pieces together |
| **Junie CLI** | Self-contained modules, and tests written against Claude's code |
| **Codex** | Independent review after each round of changes |

[AGENTS.md](../AGENTS.md) holds the rules every agent works under. Junie's briefs are in [tasks/](tasks).

## The loop

1. Claude writes a part and a short task file saying what it must do.
2. Junie writes tests from the task file in its own git worktree. If the code breaks a promise, Junie leaves a failing test and doesn't touch the code.
3. Codex reviews the change separately.
4. Claude fixes each finding, or rejects it with a reason.
5. The checks on later matches run again, and the log gets an entry.

Junie's failing tests are strict: once the flaw is fixed, the test run breaks until the "expected to fail" mark is removed. A fix can't go unnoticed.

## What Junie delivered

| Task | Result |
|---|---|
| 01 Ability catalogue | 96 abilities classified, 38 tests, accepted unchanged |
| 02 Habit statistics | Accepted unchanged, and it caught a case the spec had missed |
| 03 Database and backtest tests | 20 tests, 7 written to fail, all 7 real |
| 04 Scouting tests | 21 tests, 4 written to fail, 3 fixed and 1 rejected |
| 05 API tests | 51 tests, 2 written to fail, both real crashes |
| 06 Brief and launcher tests | 60 tests, 11 written to fail, all fixed |

## Mistakes that changed the project

- **The test could see the future.** Three of Junie's failing tests on 24 December showed later matches leaking into Claude's backtest.
- **The score wasn't the coach's score.** Codex found that Claude's accuracy for Answer it included calls the screen would never show. Every check now scores what the screen shows.
- **Advice the data couldn't support.** Answer it told coaches to send help. The count couldn't tell defenders who moved from ones already there, so the advice was removed.
- **One league hid the other.** One test date for everything couldn't be fair to both leagues. Each now has its own date and its own pass or fail.
- **Two reviewers, one leak.** Junie and Codex separately found that the Brief could print a site forecast for a league where the check had failed.

## What this shows

The agent that wrote the code missed most of its own mistakes. Separate agents with separate briefs caught them, and screenshots of the real screens caught several that no test did.
