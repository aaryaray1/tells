import hashlib
import json

import duckdb

from tells.config import CACHE_DIR, ROOT

FILES = {
    "habits": ("habit_test.json", ("backtest.py", "habits.py", "scout.py", "store.py")),
    "sites": ("site_test.json", ("backtest.py", "habits.py", "sites.py", "store.py")),
    "answers": ("answer_test.json", ("answers.py", "backtest.py", "sites.py", "store.py")),
    "mirror": ("mirror_test.json", ("backtest.py", "mirror.py", "sites.py", "store.py")),
}


def version(con, name):
    """Names the database build and analysis code that a saved result came from."""
    digest = hashlib.sha256(con.execute("select generation from build_info").fetchall()[0][0].encode())
    for source in FILES[name][1]:
        digest.update((ROOT / "tells" / source).read_bytes())
    return digest.hexdigest()


def save(con, name, result, folder=CACHE_DIR):
    path = folder / FILES[name][0]
    fresh = path.with_suffix(".new")
    text = json.dumps(result | {"version": version(con, name)}, indent=1, allow_nan=False)
    fresh.write_text(text, encoding="utf-8")
    fresh.replace(path)


def current(con, name, folder=CACHE_DIR):
    """Returns the saved result, or nothing when it came from other data or code."""
    path = folder / FILES[name][0]
    if not path.exists():
        return None
    result = json.loads(path.read_text(encoding="utf-8"))
    try:
        return result if result.get("version") == version(con, name) else None
    except duckdb.CatalogException:
        return None
