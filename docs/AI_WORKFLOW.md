# How AI tools built Tells

Facts only, drawn from [BUILD_LOG.md](BUILD_LOG.md), git history and the saved Junie and Codex records. Aarya set the goal and the rules. AI agents wrote the code.

Every screenshot uses made-up teams and matches, because the match data can't be published. [How the pictures are made](#how-the-pictures-are-made) says how to take them again.

## Who did what

| Tool | Job |
|---|---|
| **Claude Code** | Design, data extraction, statistics, screens, putting the pieces together |
| **Junie CLI** | Self-contained modules, and tests written against Claude's code |
| **Codex** | Independent review after each round of changes, and a fact check of this page |

[AGENTS.md](../AGENTS.md) holds the rules every agent works under. Junie's briefs are in [tasks/](tasks).

## The loop

1. Claude writes a part and a short task file saying what it must do.
2. Junie writes tests from the task file. If the code breaks a promise, Junie leaves a failing test and doesn't touch the code.
3. Codex reviews the change separately.
4. Claude fixes each finding, or rejects it with a reason.
5. The checks on later matches run again, and the log gets an entry.

Junie's failing tests are strict: once the flaw is fixed, the test run breaks until the "expected to fail" mark is removed. A fix can't go unnoticed.

## In numbers

| | 24 to 28 December |
|---|---|
| Codex reviews | 16, and every one found something |
| Codex findings | 176: 59 high, 109 medium, 8 low |
| Junie tasks | 6, with 24 tests written to fail. 23 led to a fix and 1 was rejected |

A finding is one Codex reported. A few were rejected, and later reviews sometimes returned to an earlier problem.

## Four moments, with evidence

### 1. The test could see the future

Tells promises to test forecasts only on matches it never saw. On 24 December Claude's first backtest broke that promise. Junie's tests found three ways later matches leaked in, and two other flaws in the same file.

The flawed version is still in git, so this is a fresh run of Junie's tests against it, and then against the fix.

![Junie's tests: 5 failed and 7 passed on the first version, 12 passed after the fix](showcase/leak.png)

### 2. Advice the data couldn't support

The first "Answer it" screen told coaches to "send help early" and "aim for 2 or 3 defenders". It gave that order for every trusted smoke. Codex marked this as high severity: the count couldn't tell defenders who moved from ones already standing there.

Both versions below read the same made-up matches. The new one says there isn't enough evidence for a number.

![The 25 December screen says to send help early. The current one says there is not enough evidence](showcase/answer-before-after.png)

### 3. Two reviewers, one leak

On 28 December the Brief could print a site forecast for a league where that forecast had failed its check. Junie and Codex found it separately. It was fixed before the Brief was first committed, so the proof is Junie's saved transcript.

![Junie's transcript, with the league test failing](showcase/junie-league-leak.png)

### 4. Can the checks be fooled?

On 29 December Claude built seasons of made-up matches with known patterns inside. Some are real and last all season. Others are empty, such as smokes that say nothing about the site. They go through the same database build and the same checks as real matches.

![Results over six made-up seasons: 44 of 78 real patterns found, 0 of 30 empty ones passed](showcase/known-answers.png)

No empty pattern passed. The checks also missed 34 of the 78 real ones, and 25 of those were player habits. So a pass means something, but "not used as a forecast" doesn't mean the habit isn't there. Six seasons is a small test, and Claude chose the patterns.

Junie tested this test as well. One of its failing tests showed that the "fading" habits changed one series late in a short season. After the fix, single results moved between passed and failed while the total over three seasons stayed the same, so the run was doubled to six.

## What Junie delivered

| Task | Result |
|---|---|
| 01 Ability catalogue | 96 abilities classified, 38 tests, accepted unchanged |
| 02 Habit statistics | Accepted unchanged, and it caught a case the spec had missed |
| 03 Database and backtest tests | 20 tests, 7 written to fail, all 7 real |
| 04 Scouting tests | 21 tests, 4 written to fail, 3 fixed and 1 rejected |
| 05 API tests | 51 tests, 2 written to fail, both real crashes |
| 06 Brief and launcher tests | 60 tests, 11 written to fail, all fixed |
| 07 Demo tests | 27 tests, 6 written to fail, all fixed. Codex found the same 4 crash cases separately |

## Other mistakes that changed the project

- **The score wasn't the coach's score.** Codex found that Claude's accuracy for Answer it included calls the screen would never show. Every check now scores what the screen shows.
- **One league hid the other.** One test date for everything couldn't be fair to both leagues. Each now has its own date and its own pass or fail.
- **This page was wrong too.** Codex checked these documents against git on 29 December and found three false statements in the build log. They are corrected there.
- **Nobody read the sentence.** The Utility screen said a forecast "did no clearly better" from 25 to 29 December. Tests and reviews all missed it. Claude saw it in a screenshot taken for this page.

## What the demo looks like

The Brief for a made-up opponent. The end of the page lists what passed and what was left out.

![The match Brief on made-up data](showcase/demo-brief.png)

More: [Utility](showcase/demo-utility.png) and [Mirror](showcase/demo-mirror.png).

## What this shows

The agent that wrote the code missed many of its own mistakes. Separate agents with separate briefs caught them, and screenshots caught several that no test did.

## How the pictures are made

[`showcase/capture.py`](showcase/capture.py) reruns the evidence and photographs it. The dark boxes hold real output, copied into a plain page so it can be read. The failure lists are shortened to the test names and totals.

```bash
python -m tells demo --port 8777
python docs/showcase/capture.py "path/to/msedge or chrome"
```

Run the second line in another terminal. The Junie transcript picture needs the saved log, which isn't in the repo. The before and after picture also needs commit `4967cdd` running on the demo data, passed with `--old`.
