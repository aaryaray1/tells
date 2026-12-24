# Tells: rules for coding agents

Tells is a VALORANT scouting tool for Cloud9 coaches. It finds an opponent's habits, tests which ones actually predict the next round, and turns the same lens on Cloud9.

## Never break these
- Never commit match data or anything built from it: `.zst`, `.jsonl`, `.parquet`, databases, copies of `meta/`. Derived files go in `.cache/`.
- Data lives outside the repo. Read its path from `STL_DATA_DIR`, default `../stl-hackathon-2026-grid-starter`.
- Tests use small synthetic events, never real match data.
- Never join match data with video to profile a pro player.
- No rank, MMR or overall skill score. Riot's developer policy bans it.
- No Riot or team artwork. We draw our own maps and icons.

## Numbers
- Every number shown to a coach carries its sample: rounds counted, rounds possible, matches.
- Say "cast from", never "lands at". The data has no landing positions.
- A claim about prediction is measured on later matches the model never saw, against a stated baseline.

## Code
- Python 3.12, package `tells/`, tests in `tests/`. Run `python -m pytest -q` and `python -m ruff check .`.
- Comments and docstrings are one line at most, and only when the code can't say it.
- Keep parsing, statistics and presentation in separate modules. Statistics functions are pure.
- Stay inside the files your task names. Report problems you see elsewhere instead of fixing them.

## Data facts
- Positions are `x, y` in centimetres. During a round each living player gets a new one about every 1.6 seconds (median, measured on one match).
- Round time zero is `round-ended-freezetime`, the barrier drop.
- `seriesState` is complete only when `includesFullState` is true. Otherwise missing means unchanged.
- An event type with `!` reverses an earlier event. Drop rolled-back games and rounds.
- Two VALORANT files contain two feed sessions. Treat them separately and check `session_valid`.
