import hashlib
import json
import tempfile
from pathlib import Path

import duckdb

from tells.config import CACHE_DIR, ROOT

FILES = {
    "habits": ("habit_test.json", ("backtest.py", "habits.py", "scout.py", "store.py")),
    "sites": ("site_test.json", ("backtest.py", "habits.py", "scout.py", "sites.py", "store.py")),
    "answers": ("answer_test.json", ("answers.py", "backtest.py", "scout.py", "sites.py", "store.py")),
    "mirror": ("mirror_test.json", ("backtest.py", "mirror.py", "sites.py", "store.py")),
}
PARTS = {
    "habits": ("cutoffs", "weights", "kinds", "brief"), "sites": ("cutoffs", "leagues"),
    "answers": ("cutoffs", "leagues"), "mirror": ("cutoffs", "metrics"),
}


def whole(result, name):
    """Tells whether a result has every part the screens read."""
    return isinstance(result, dict) and all(isinstance(result.get(part), dict) for part in PARTS[name])


def version(con, name):
    """Names the database build and analysis code that a saved result came from."""
    digest = hashlib.sha256(con.execute("select generation from build_info").fetchall()[0][0].encode())
    for source in FILES[name][1]:
        digest.update((ROOT / "tells" / source).read_bytes())
    return digest.hexdigest()


def seal(result):
    """Sums up a whole result, so any damage to the saved file shows."""
    return hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()


def sealed(con, name, result):
    if not whole(result, name):
        raise ValueError(f"The {name} result is missing one of {', '.join(PARTS[name])}")
    plain = json.loads(json.dumps(result | {"version": version(con, name)}, allow_nan=False))
    return plain | {"seal": seal(plain)}


def save(con, name, result, folder=CACHE_DIR):
    path = folder / FILES[name][0]
    text = json.dumps(sealed(con, name, result), indent=1)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=folder, prefix=path.stem, suffix=".new", delete=False) as file:
        fresh = Path(file.name)
        file.write(text)
    try:
        fresh.replace(path)
    finally:
        fresh.unlink(missing_ok=True)


def current(con, name, folder=CACHE_DIR):
    """Returns the saved result, or nothing when it is damaged or came from other data or code."""
    path = folder / FILES[name][0]
    if not path.exists():
        return None
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
        intact = whole(result, name) and result.pop("seal", None) == seal(result)
        return result if intact and result["version"] == version(con, name) else None
    except (duckdb.CatalogException, ValueError):
        return None
