# Build log

Raw facts for the bonus write-up. One entry per working session: what was handed to which tool, what came back, what was wrong, what changed. Aarya's own reactions go under "In my words" and are only ever written by Aarya.

## 2026-12-24

**Tools:** Claude Code wrote the code. Junie CLI 26.12.2 installed, not signed in yet, so it has built nothing so far.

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

**In my words**

