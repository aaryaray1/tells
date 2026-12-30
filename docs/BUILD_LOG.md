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
- Measured results are kept out of this public file, because they come from the match data. The extractor compares its team scores and player kills with the official totals each time it reads a match.
- Substitutes are now handled. Teams list them as `inactive`, and the code demanded exactly 10 players.

**Handoffs**
- Junie, task 01: classified all 96 ability IDs with 38 tests, stayed inside its two files, and listed the ambiguous choices. Accepted unchanged.
- Codex, three reviews, 9 findings: 8 fixed. One rejected, about the last full snapshot holding stale totals.

**Go/no-go test**
- Tested whether habits and early positions predict later matches, against simple baselines, then repeated it after the substitute fix.
- The prototype's league average included later matches. The backtest then used one calendar cutoff. Claude believed nothing after it was used, but Junie's tests showed otherwise the same evening (task 03 below).
- Results stay in `.cache/`. That day they were printed, not saved, and the site test was a script outside the repo.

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

## 2026-12-28

**Tools:** Claude Code built the Brief, the launcher and the league checks. Junie CLI tested the API (task 05), then the Brief and launcher (task 06), each in its own git worktree while Claude kept working. Codex reviewed the result.

**Built**
- Brief: a printable match plan that uses only forecasts which passed a check in that league. It lists what passed and what didn't.
- `python -m tells`: one command that extracts, builds, checks and serves.
- Separate test dates for VCT and Game Changers. Their seasons end months apart, so one shared date couldn't test both fairly. Claude noticed while deciding what the Brief may print.
- README and methodology.

**Went wrong**
- One pooled test had hidden the difference between leagues. Each forecast now passes or fails per league, Answer it warns when its reads fail, and the Brief doesn't use them.
- Claude had put a range on the habit forecast against only one of its two rivals. Both now need one. How much to trust other players is now chosen from earlier matches. The idea came after seeing the later results, and the methodology says so.
- The same query gave different answers between runs. Two positions for one player at one timestamp were picked at random. The last one written is now kept.
- Claude's first cache warm-up ran inside the API and hung the test suite. It moved to the launcher.
- The Brief had no floor on how common a habit must be. It now asks for at least 20% of rounds.
- Two tabs came up blank in screenshots. The browser had kept an old page that pointed at deleted scripts, which would have hit anyone after an update. The server now makes browsers check again.

**Made faster**
- One step in Answer it took nearly all of its time. It was rewritten without a loop, and the old and new versions gave identical output on the real data. The Brief loads in a few seconds.

**Handoffs**
- Junie, task 05: 51 API tests, 2 written to fail. Both were real crashes, on a cast without a position and on a death without one. Both fixed.
- Junie, task 06: 60 tests, 11 written to fail, for 5 kinds of flaw. The most serious: site reads could appear for a league whose check had failed. All fixed. Some of its tests were then adapted to stricter rules.
- Codex: 18 findings. It found the same league leak on its own, and also that a pass could rest on a single match, that site calls hid a condition, and that the launcher could serve an outdated database. 17 led to changes. One was rejected, because the case it describes doesn't come up in this data.
- Codex, second review: 6 findings, all fixed. A map could pass on other maps' results, a site call didn't warn when the opponent's own plants disagreed, and the pins Claude had moved apart no longer showed the true spot. One of the 6 was a sample size Claude had already reported as fixed.
- Claude's fix for the map check crashed on the real data while its own unit test passed, because the test supplied a column the real code never made. The end-to-end test now covers it.
- The server repeated the same heavy work when requests came in during warm-up, and used so much memory that it stopped answering. Claude found it by loading many briefs at once. A second request now waits for the first.
- Codex, third review, before the push: 19 findings, 18 fixed as suggested. The main one: the Brief's checks scored longer lists than the page prints, so a line could borrow a pass from advice nobody sees. Habits, site calls and smoke reads are now scored on exactly the lines the page would have printed, and a fix needs teams that trailed earlier to still trail later.
- The other one asked for exact match end times. Claude widened the safety margin after a match's last map instead of extracting every match again.
- Codex, fourth review, after the push: 16 findings, all fixed. The main one: the site check still scored opponents that had never attacked on that map before the test date, which the Brief couldn't have shown. Claude had already reported those totals to Aarya and had to correct them.
- One finding was about a test Claude wrote for the setup lock. It would have passed with no lock at all.
- Codex, fifth review: 16 findings, all fixed. A forecast against a rival that was exactly right crashed the setup. The site check could also name the wrong usual site, because it skipped plants without a readable position, and one unusual team could make a weakness look lasting.
- It also stopped a bad suggestion from Claude: giving Junie the map outline as a task, though Aarya had already decided to keep that smoothing.
- Claude had fixed damaged results with a list of required parts, and Codex got past it. Each saved result now carries a checksum of all its contents.
- Codex, sixth review: 9 findings, all fixed. One unusual team could still make a weakness look lasting, because it also shaped the rates the others were compared with. The check now runs again without each team in turn.
- The checksum had replaced the list of required parts, and Codex showed that both are needed: a checksum can't tell that a result was incomplete when it was saved.
- Claude had told Aarya the match files could be deleted to save space. That was safe only while the match lists stayed the same, so the app now checks them too.

**In my words**

## 2026-12-29

**Tools:** Claude Code built the demo, the known-answer test and the showcase. Codex checked the claims in these documents, then reviewed the code. Junie CLI 26.12.2 tested the demo (task 07) in its own git worktree.

**Built**
- `python -m tells demo`: a season of made-up matches that goes through the real database build, checks and screens. Every page says it is made up. The screenshots needed it, because pictures of real results can't be published.
- `python -m tells.known_answers`: made-up seasons with real and empty patterns planted in them. Over six seasons the checks found 44 of 78 real patterns, and none of the 30 empty ones passed.
- `docs/showcase/`: pictures for the AI workflow page, and the script that takes them.

**Went wrong**
- In the first made-up season every player had spots nobody else used. Tells failed those habits, because other players' rates could only make the forecast worse. The season was made more like real play. The checks weren't changed.
- The Utility screen said "the forecast did no clearly better", and had since 25 December. No test or review caught it. Claude saw it in a screenshot.
- Three statements in this log were wrong, two of them about the first backtest. Codex found them by comparing the log with git, and they are corrected above.
- The picture script would have photographed any server it was pointed at, including one with real results. Codex caught that. It now refuses unless every team is made up.
- One season failed three seconds into a run and didn't fail again. The cause is unknown. The script now prints the exit code, and it kept the old picture as it should.

**Made faster**
- Three made-up seasons took 2 minutes 31 seconds, then 1 minute, with identical output. The generator had made a table for every player in every round.

**Handoffs**
- Codex, fact check of these documents: three statements wrong, corrected.
- Codex, two reviews: 5 findings, all fixed. Four were about the demo and picture script failing badly. The second review found that the fix for a damaged demo still trusted one with a missing table.
- Junie, task 07: 27 tests, 6 written to fail, all fixed. Four were the damaged-demo cases that Codex also reported. The other two were its own: fading habits changed one series late, and a map without a verdict was ignored.

**In my words**
