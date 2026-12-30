# Tells

Tells finds the habits a VALORANT team repeats, tests which ones carry over to later matches, and gives a coach a short brief to take into the next match. Then it turns the same lens on your own team.

Built for Cloud9 coaches, for the Sky's The Limit 2026 Cloud9 x JetBrains hackathon, Category 1.

## Why another scouting tool

Most scouting tools show what a team did. A coach needs to know what they will do again. Tells checks every forecast on later matches it never saw, against a simple guess, separately for each league. If a forecast fails, the match brief doesn't use it as one and says why.

## What's in it

| Screen | What a coach gets |
|---|---|
| **Brief** | A match plan to print, with its checks: their strongest habits, their Operator player, where their attacks go, and what your team should fix first |
| **Utility** | Where each player casts traps, recon, smokes, stall and flashes, how often, and the rounds behind it |
| **Weapons** | Who holds the Operator, Outlaw, Marshal or Odin, where, and how far forward by time in the round |
| **Site reads** | Where the attack goes, from where attackers stand 10 seconds in |
| **Answer it** | Which site an opponent's first smoke points to, and how defenders set up against it |
| **Mirror** | The same report on your own team: untraded deaths, early deaths and utility lost at death, against teams in the same league |

You can filter by map, side, player, agent, patch and lineup. Every number shows the rounds and maps behind it.

## Run it

You need Python 3.12 or newer, Node 22.12 or newer, and about 3 GB of free disk space.

```bash
git clone https://github.com/cloud9esports/stl-hackathon-2026-grid-starter.git
git clone https://github.com/aaryaray1/tells.git
cd tells
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cd web
npm ci
npm run build
cd ..
python -m tells
```

In Windows PowerShell, use `.\.venv\Scripts\Activate.ps1` instead of the `source` line. Every other line is the same.

The first start reads every match, builds the database and runs the checks, which can take 25 minutes on a laptop. After that it starts straight away. Open http://localhost:8765.

Once the database is built, `python -m tells` also runs without the match files.

If the match data is somewhere else, set `STL_DATA_DIR` to its folder. After an update, run `python -m tells setup` to refresh whatever is out of date.

Run the tests with `python -m pytest -q`. They use small made-up matches, so they don't need the data.

### Try it without the match data

```bash
python -m tells demo
```

This makes up a season of matches, runs the same checks on it and opens the same screens. It takes about a minute the first time, and every page says the matches are made up. You still need the install and `npm run build` steps above, but not the first `git clone`.

## How it works

```
GRID match files ──> extract ──> tables ──> store ──> DuckDB ──> scout, sites, answers, mirror ──> brief ──> screens
                                                         └──────> checks on later matches ──────────┘
```

- **`tells/replay.py`, `extract.py`** replay each match feed event by event and undo rolled-back rounds. Team scores and player kills are compared with the official totals.
- **`tells/store.py`** builds one DuckDB file.
- **`tells/scout.py`, `sites.py`, `answers.py`, `mirror.py`** do the statistics.
- **`tells/backtest.py`** and the `run` functions beside each part do the checks on later matches.
- **`tells/brief.py`** keeps what passed its check.
- **`tells/demo.py`** makes up matches, and **`known_answers.py`** uses them to test the checks.
- **`tells/api.py`** and **`web/`** are the server and the screens.

[docs/METHODOLOGY.md](docs/METHODOLOGY.md) explains how the forecasts are made and tested. [docs/AI_WORKFLOW.md](docs/AI_WORKFLOW.md) shows how Junie, Claude Code and Codex built this together, with evidence of what went wrong.

## Limits

- The data shows where an ability was **cast from**, not where it landed.
- Players' positions arrive at intervals, not all the time, so quick peeks can be missed.
- The checks cover whole teams. They don't cover views filtered to one player, agent, patch or lineup, and the screens say so.
- Links between setups and won rounds are links, not proof of cause.

## Data and licence

The code is under the [MIT licence](LICENSE). The match data is not included. It belongs to GRID, Riot Games and Cloud9, and is licensed only for this hackathon. This repo holds no match data and no results made from it.

Tells isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games and all associated properties are trademarks or registered trademarks of Riot Games, Inc.
