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

**Measured**
- On the first 40 matches: 200 of 200 team scores and 1000 of 1000 player kill totals equal the official box score.
- In a random 48 matches, 14 rounds were started and then rolled back.

- First full run, 857 matches: 41,389 usable rounds, 1,200 dropped. Every mismatch with the official totals was in a game with a dropped round.
- 1,158 of those drops were our bug. Teams list substitutes as `inactive`, and the code demanded exactly 10 players.

**Handoffs**
- Junie, task 01: classified all 96 ability IDs with 38 tests, stayed inside its two files, and listed the ambiguous choices. Accepted unchanged.
- Codex, three reviews, 9 findings: 8 fixed. One rejected: it worried the last full snapshot could hold stale totals, and the full run showed no such mismatch.

**Go/no-go prototype** (before the substitute fix, so to be repeated)
- Attack site from the first 10 seconds, later matches only, planted rounds only: model 66.1%, site most attackers are nearest to 56.4%, map's most common site 48.0%, team's own favourite site 46.6%. n = 8,085.
- Placeable habits, earlier matches against later ones: seen in 70%+ of rounds, later 65%. Seen in 50-70%, later 46%. Seen in 30-50%, later 28%.
- Squared error against later rates, placeables: raw rate 0.0458, league average 0.0665, blend of both 0.0338.
- Operator positions did not hold up, but only 37 habits had enough rounds to test.

**Corrected results** (all 857 matches, substitutes handled; these replace the prototype numbers)
- Valid sessions: 3,966 of 3,966 team scores and 19,874 of 19,879 player kill totals equal the official ones. 40,595 rounds in the database.
- The prototype's league average included later matches. The backtest now uses one calendar cutoff, 2026-02-26, and nothing after it.
- Placeables, 435 habits from 63 players: seen in 70%+ of rounds, later 63%. Seen in 50-70%, later 44%. Seen in 30-50%, later 29%.
- Placeables, squared error on later rates: raw 0.0452, league 0.0487, blend 0.0326. That is 28% below raw (95% interval 21-35%, resampling players).
- Recon is the exception: the league average alone (0.0297) beats the blend (0.0364). Where a player scouts from says little about that player.
- Operator: 12 habits with enough rounds. Too few to conclude anything.

**Also went wrong**
- Claude read a finished waiting loop as a finished rebuild and ran the backtest on half-written tables. It was caught by a missing file error and run again.

**Handoffs, continued**
- Junie, task 02: habit statistics accepted unchanged. It found a case the spec had missed, zero rounds with zero weight, and made it an error.

- Junie, task 03: 13 passing tests plus 7 written to fail, each proving a real flaw in Claude's code. Three let later matches influence the backtest. All 7 are fixed and now pass, 92 tests in total.
- After those fixes the placeables result held: 430 habits from 62 players, blend 0.0326 against raw 0.0453, 28% lower (22-35%).

**Site prediction, corrected data:** first 10 seconds 66.4%, nearest site 56.5%, map's most common site 48.3%, team's favourite site 46.8%. n = 8,254 planted rounds. Still a prototype script outside the repo.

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
- Answer it: names the site from an opponent's first smoke and suggests how many defenders to send. Traps were tried first and dropped, because they didn't name the site better than guessing. Results stay in `.cache/answer_test.json`, made by `python -m tells.answers`.
- Its test totals changed between two runs of the same code. Claude noticed on a screenshot. The cause was two smokes at the same moment in one round, picked in random order.

**Handoffs**
- Junie, task 04, first run stopped after opening its files, cause unknown. The second run delivered 21 tests, 4 written to fail.
- Fixed 3: two teammates starting a round with the same weapon counted as one holder, the evidence list stopped at 60 rounds, small stray islands stayed on the map.
- Rejected 1: holes about 2 m wide get filled. Positions arrive about every 1.6 seconds, so the outline needs that smoothing.

**In my words**

