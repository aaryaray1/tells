import argparse
import json
import os
import subprocess
import sys
import threading

import duckdb
import uvicorn

from tells import api
from tells.config import CACHE_DIR, DATA_DIR
from tells.extract import fingerprint, series_jobs
from tells.lock import alone
from tells.manifest import has_data
from tells.results import FILES, current
from tells.store import DB_PATH, FORMAT, connect, generation, lists

MODULES = {"habits": "backtest", "sites": "sites", "answers": "answers", "mirror": "mirror"}


def run(module):
    print(f"Running tells.{module}", flush=True)
    done = subprocess.run([sys.executable, "-m", f"tells.{module}"], stdout=subprocess.DEVNULL, check=False)
    if done.returncode:
        raise SystemExit(f"tells.{module} failed. Run python -m tells.{module} to see why.")


def built_from(path):
    """Names the build a database came from, or nothing when there is none that this version can read."""
    if not path.exists():
        return None
    try:
        with duckdb.connect(str(path), read_only=True) as con:
            build, made_as = con.execute("select generation, format from build_info").fetchall()[0]
            return build if made_as == FORMAT else None
    except (duckdb.Error, IndexError):
        return None


def usable_alone():
    """Tells whether a finished database can be used without the match files. A corrected match list means it can't."""
    if built_from(DB_PATH) is None:
        return False
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        made_with = json.loads(con.execute("select lists from build_info").fetchall()[0][0])
    changed = [name for name, digest in lists(DATA_DIR).items() if made_with.get(name) != digest]
    if changed:
        raise SystemExit(f"{', '.join(changed)} changed since the database was made. Restore the match files in {DATA_DIR} "
                         "so it can be rebuilt, or put the earlier version of the list back.")
    return True


def stale(con):
    return [name for name in FILES if current(con, name) is None]


def outdated(tables):
    """Tells whether any match file or extraction code changed since the tables were made."""
    for series, *inputs in series_jobs():
        try:
            made_from = json.loads((tables / f"{series}.done").read_text())["inputs"]
        except (OSError, ValueError, KeyError, TypeError):
            return True
        if made_from != fingerprint(series, *inputs):
            return True
    return False


def ready():
    """Tells whether the database is current and checked. Without the match files, a finished database is enough."""
    if has_data():
        if outdated(CACHE_DIR / "tables") or built_from(DB_PATH) != generation(CACHE_DIR / "tables", DATA_DIR):
            return False
    elif not usable_alone():
        return False
    with connect() as con:
        return not stale(con)


def prepare():
    """Goes from the match files to a tested database, skipping whatever is already done."""
    if has_data():
        run("extract")
        if built_from(DB_PATH) != generation(CACHE_DIR / "tables", DATA_DIR):
            run("store")
    elif not usable_alone():
        problem = "The database was made by another version of Tells and has to be rebuilt, but there is no" if DB_PATH.exists() else "No"
        raise SystemExit(f"{problem} match data in {DATA_DIR}. Clone the hackathon starter there, or set STL_DATA_DIR.")
    with connect() as con:
        waiting = stale(con)
    for name in waiting:
        run(MODULES[name])


def serve(host, port):
    if not (api.SITE / "index.html").is_file():
        raise SystemExit("The screens aren't built yet. Run npm ci and npm run build in the web folder.")
    threading.Thread(target=api.warm_up, daemon=True).start()
    uvicorn.run(api.app, host=host, port=port)


def demo(host, port):
    """Opens Tells on made-up matches, kept in their own folder away from the real ones."""
    folder = CACHE_DIR / "demo"
    env = os.environ | {"TELLS_CACHE_DIR": str(folder), "STL_DATA_DIR": str(folder / "data")}
    for step in (["tells.demo"], ["tells", "--host", host, "--port", str(port)]):
        done = subprocess.run([sys.executable, "-m", *step], env=env, check=False)
        if done.returncode:
            raise SystemExit(done.returncode)


def main():
    parser = argparse.ArgumentParser(prog="python -m tells", description="Prepare the match data and open Tells")
    parser.add_argument("step", nargs="?", choices=("serve", "setup", "demo"), default="serve")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.step == "demo":
        return demo(args.host, args.port)
    if args.step == "setup" or not ready():
        with alone("setup"):
            if args.step == "setup" or not ready():
                prepare()
    if args.step == "serve":
        serve(args.host, args.port)


if __name__ == "__main__":
    main()
