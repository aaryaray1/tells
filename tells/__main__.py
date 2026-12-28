import argparse
import json
import subprocess
import sys
import threading
import time
from contextlib import contextmanager

import duckdb
import uvicorn

from tells import api
from tells.config import CACHE_DIR, DATA_DIR
from tells.extract import fingerprint, series_jobs
from tells.results import FILES, current
from tells.store import DB_PATH, connect, generation

MODULES = {"habits": "backtest", "sites": "sites", "answers": "answers", "mirror": "mirror"}


def run(module):
    print(f"Running tells.{module}", flush=True)
    done = subprocess.run([sys.executable, "-m", f"tells.{module}"], stdout=subprocess.DEVNULL, check=False)
    if done.returncode:
        raise SystemExit(f"tells.{module} failed. Run python -m tells.{module} to see why.")


def built_from(path):
    """Names the build a database came from, or nothing when there is no usable database."""
    if not path.exists():
        return None
    try:
        with duckdb.connect(str(path), read_only=True) as con:
            return con.execute("select generation from build_info").fetchall()[0][0]
    except (duckdb.Error, IndexError):
        return None


def stale(con):
    return [name for name in FILES if current(con, name) is None]


def has_data():
    return (DATA_DIR / "val" / "series.csv").exists()


def outdated(tables):
    """Tells whether any match file or extraction code changed since the tables were made."""
    for series, *inputs in series_jobs():
        try:
            made_from = json.loads((tables / f"{series}.done").read_text())["inputs"]
        except (OSError, ValueError, KeyError, TypeError):
            return True
        if made_from != fingerprint(*inputs):
            return True
    return False


@contextmanager
def alone():
    """Lets one launcher prepare at a time, since DuckDB keeps other processes out of an open file."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    told = False
    while True:
        try:
            lock = duckdb.connect(str(CACHE_DIR / "setup.lock"))
            break
        except duckdb.IOException:
            if not told:
                print("Another window is preparing the matches. Waiting for it", flush=True)
            told = True
            time.sleep(1)
    try:
        yield
    finally:
        lock.close()


def ready():
    """Tells whether the database is current and checked. Without the match files, a finished database is enough."""
    built = built_from(DB_PATH)
    if built is None or (has_data() and (outdated(CACHE_DIR / "tables") or built != generation(CACHE_DIR / "tables", DATA_DIR))):
        return False
    with connect() as con:
        return not stale(con)


def prepare():
    """Goes from the match files to a tested database, skipping whatever is already done."""
    if has_data():
        run("extract")
        if built_from(DB_PATH) != generation(CACHE_DIR / "tables", DATA_DIR):
            run("store")
    elif built_from(DB_PATH) is None:
        raise SystemExit(f"No match data in {DATA_DIR}. Clone the hackathon starter there, or set STL_DATA_DIR.")
    with connect() as con:
        waiting = stale(con)
    for name in waiting:
        run(MODULES[name])


def serve(host, port):
    if not api.SITE.exists():
        raise SystemExit("The screens aren't built yet. Run npm ci and npm run build in the web folder.")
    threading.Thread(target=api.warm_up, daemon=True).start()
    uvicorn.run(api.app, host=host, port=port)


def main():
    parser = argparse.ArgumentParser(prog="python -m tells", description="Prepare the match data and open Tells")
    parser.add_argument("step", nargs="?", choices=("serve", "setup"), default="serve")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.step == "setup" or not ready():
        with alone():
            if args.step == "setup" or not ready():
                prepare()
    if args.step == "serve":
        serve(args.host, args.port)


if __name__ == "__main__":
    main()
