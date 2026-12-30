import argparse
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

from tells import brief, results
from tells.demo import MAPS, Season, make

CHECKS = ("backtest", "sites", "answers", "mirror")
# What the made-up season really contains, by part of the Brief, name and league
PLANTED = {
    **{("habits", kind, league): True for kind in ("placeable", "recon", "stall") for league in ("VCT", "Game Changers")},
    **{("sites", "sites", league): True for league in ("VCT", "Game Changers")},
    **{("fixes", name, league): True for name in ("untraded", "unused") for league in ("VCT", "Game Changers")},
    ("smokes", "smokes", "VCT"): True,
    ("smokes", "smokes", "Game Changers"): False,
    **{("habits", "flash", league): False for league in ("VCT", "Game Changers")},
    **{("fixes", "early", league): False for league in ("VCT", "Game Changers")},
}


def verdicts(folder):
    """Returns what the Brief would say about each planted pattern. It must hold on every map to count as held."""
    with duckdb.connect(str(folder / "tells.duckdb"), read_only=True) as con:
        tests = {name: results.current(con, name, folder) for name in results.FILES}
    seen = {}
    for league in ("VCT", "Game Changers"):
        for name in MAPS:
            for found in brief.checks(tests, name, [league], [league]):
                seen[found["part"], found["name"], league, name] = found["status"]
    return {key: "/".join(sorted({seen.get((*key, name), "untested") for name in MAPS})) for key in PLANTED}


def play(seed, folder):
    make(folder, Season(seed))
    env = os.environ | {"TELLS_CACHE_DIR": str(folder), "STL_DATA_DIR": str(folder / "data")}
    for module in CHECKS:
        subprocess.run([sys.executable, "-m", f"tells.{module}"], env=env, stdout=subprocess.DEVNULL, check=True)
    for (part, name, league), found in verdicts(folder).items():
        print(part, name, league, found, sep="\t")


def apart(seed, folder):
    """Plays one season in its own process, so several can run side by side."""
    command = [sys.executable, "-m", "tells.known_answers", "--seeds", str(seed), "--one", str(folder)]
    done = subprocess.run(command, stdout=subprocess.PIPE, text=True, check=False)
    if done.returncode:
        raise SystemExit(f"Season {seed} failed with code {done.returncode}.")
    return done.stdout


def score(rows):
    """Counts how many real patterns were found and how many empty ones wrongly passed."""
    held = {truth: [found == "held" for key, found in rows if PLANTED[key] is truth] for truth in (True, False)}
    return {"real": len(held[True]), "found": sum(held[True]), "empty": len(held[False]), "fooled": sum(held[False])}


def main():
    parser = argparse.ArgumentParser(description="Does Tells find patterns planted in made-up seasons, and reject noise?")
    parser.add_argument("--seeds", type=int, nargs="+", default=[7, 8, 9, 10, 11, 12])
    parser.add_argument("--one", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.one:
        return play(args.seeds[0], args.one)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as room, ThreadPoolExecutor(2) as pool:
        printed = list(pool.map(lambda seed: apart(seed, Path(room) / str(seed)), args.seeds))
    rows = [((part, name, league), found) for text in printed for part, name, league, found in (line.split("\t") for line in text.splitlines())]
    print(f"{'Planted pattern':<34}{'Real?':<8}" + "".join(f"season {seed:<5}" for seed in args.seeds))
    for key, truth in PLANTED.items():
        print(f"{key[0] + ' ' + key[1] + ', ' + key[2]:<34}{'yes' if truth else 'no':<8}" + "".join(f"{found:<12}" for k, found in rows if k == key))
    total = score(rows)
    print(f"\nReal patterns found: {total['found']} of {total['real']}\nEmpty patterns that wrongly passed: {total['fooled']} of {total['empty']}")


if __name__ == "__main__":
    main()
