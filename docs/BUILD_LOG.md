# Build log

Raw facts for the bonus write-up. One entry per working session: what was handed to which tool, what came back, what was wrong, what changed. Aarya's own reactions go under "In my words" and are only ever written by Aarya.

## 2026-12-24

**Tools:** Claude Code wrote the extractor. Junie CLI 26.12.2 built the ability catalogue (task 01). Codex reviewed the code.

**Decided**
- Dropped the rank estimate from the original idea. Riot's developer policy prohibits alternatives to its ranking system.
- Official match data first, footage as a stretch goal.

**Built**
- Extractor that replays each match feed and undoes rolled-back games, rounds and events.

**Went wrong**
- First version held a whole match in memory to split feed sessions. 40 matches took 85s. Streaming instead took 35s.
- `junie "task"` failed with "Incorrect function" in a terminal without a console. Piping the task through standard input works.

**Checked**
- Measured results are kept out of this public file, because they come from the match data. The extractor compares its team scores and player kills with the official totals on every run.
- Substitutes are now handled. Teams list them as `inactive`, and the code demanded exactly 10 players.

**Handoffs**
- Junie, task 01: classified all 96 ability IDs with 38 tests, stayed inside its two files, and listed the ambiguous choices. Accepted unchanged.
- Codex, three reviews, 9 findings: 8 fixed. One rejected, about the last full snapshot holding stale totals.

**Go/no-go test**
- Tested whether habits and early positions predict later matches, against simple baselines, then repeated it after the substitute fix.
- The prototype's league average included later matches. The backtest now uses one calendar cutoff and nothing after it.
- Results stay in `.cache/`, made by `python -m tells.backtest` and `python -m tells.sites`.

**Also went wrong**
- Claude read a finished waiting loop as a finished rebuild and ran the backtest on half-written tables. It was caught by a missing file error and run again.

**Handoffs, continued**
- Junie, task 02: habit statistics accepted unchanged. It found a case the spec had missed, zero rounds with zero weight, and made it an error.

- Junie, task 03: 13 passing tests plus 7 written to fail, each proving a real flaw in Claude's code. Three let later matches influence the backtest. All 7 are fixed and now pass, 92 tests in total.
- The habit test was rerun after those fixes.

**In my words**

## 2026-12-25

**Tools:** Claude Code built the site reads screen. Junie CLI 26.12.2 tested the scouting engine and maps (task 04).

**Built**
- Site reads: where attackers stand 10 seconds in, and which site they go on to plant. In `tells/sites.py`, replacing the prototype.
- Sites are labelled from public callout positions (valorant-api.com).
- The test compares simple baselines, a forecast from where most attackers stand, the same forecast mixed with the team's own record, and a model. Results stay in `.cache/site_test.json`, made by `python -m tells.sites`.

**Went wrong**
- The first version counted attackers who had already died by the 10 second mark, and could place a cast using a position seen after it.
- It also counted only plants with a known site as plants. All three were Claude's, and Codex caught them.
- The first fix still missed players revived on the spot where they died, because positions are only written when they change. Codex caught that too.

**Built, continued**
- Mirror: the same report on Cloud9, with untraded deaths, early deaths and utility lost at death. Each is compared with teams in the same league on the same maps and sides.
- Candidate measures were screened on whether they carry over to later matches. The same matches are shown in the "Does it last?" panel, so it is labelled exploratory. Results stay in `.cache/mirror_test.json`, made by `python -m tells.mirror`.

**Went wrong, continued**
- Mirror first compared teams across leagues. Claude caught it while checking whether a finding was real, and peers now come from the same league.
- Codex then found 18 problems. The main ones: abilities held in twos counted as single, casts without a position were lost, one peer was enough for a verdict, and the habit backtest could see a later map of a series that spans the cutoff.
- Test panels now name the leagues their matches come from.
- One of Claude's fixes for that review made the site test crash, and Claude first compared its old results with themselves. A missing league on a screenshot gave it away, and a test now runs the whole thing.
- Codex's next review found 15 more. The main ones: the habit test scored a different set of forecasts from the ones on screen, a revived player's ability could count as lost, and Mirror treated two teams in one match as unrelated.
- Saved test results now carry the data and code they came from. A screen says it is untested when they don't match.
- Answer it: names the likely site from an opponent's first smoke, and shows where defenders stood. Other kinds of utility were tried first. Results stay in `.cache/answer_test.json`, made by `python -m tells.answers`.
- Its test totals changed between two runs of the same code. Claude noticed on a screenshot. The cause was two smokes at the same moment in one round, picked in random order.
- Codex's review of Answer it found 18 problems. The main one: Claude's headline accuracy included calls the screen would never have shown a coach. The test now follows the screen's own rules.
- The first version told coaches to send help. The count couldn't tell defenders who moved from ones already standing there, so that instruction was removed.
- The next review found 16 more. The main ones: a score for whole teams was shown beside reads filtered to one player, the Utility screen and its test could pick different habits when tied, and a match with a missing file could slip into the database.

**Handoffs**
- Junie, task 04, first run stopped after opening its files, cause unknown. The second run delivered 21 tests, 4 written to fail.
- Fixed 3: two teammates starting a round with the same weapon counted as one holder, the evidence list stopped at 60 rounds, small stray islands stayed on the map.
- Rejected 1: holes about 2 m wide get filled. Positions arrive about every 1.6 seconds, so the outline needs that smoothing.

**In my words**

