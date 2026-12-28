import csv
import re
from pathlib import PureWindowsPath

from tells.config import DATA_DIR


def checked_name(name, taken):
    """Refuses a series id that can't be a file name of its own on every system."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name) or PureWindowsPath(name).is_reserved():
        raise ValueError(f"Series id {name!r} can't be used as a file name")
    if name.casefold() in taken:
        raise ValueError(f"Series id {name!r} is listed twice")
    taken.add(name.casefold())
    return name


def inside(text):
    """Refuses a listed file outside the data folder, before anything touches the disk or network."""
    listed = PureWindowsPath(text)
    if not text or listed.drive or listed.root or ".." in listed.parts:
        raise ValueError(f"Listed file {text!r} is not inside the data folder")
    path = DATA_DIR / text
    if not path.resolve().is_relative_to(DATA_DIR.resolve()):
        raise ValueError(f"Listed file {text!r} is not inside the data folder")
    return path


def series_jobs(limit=None):
    """Lists each series with its match file and its ability file, if it has one."""
    with open(DATA_DIR / "val" / "series.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    taken = set()
    jobs = [(checked_name(row["series_id"], taken), inside(row["file"]),
             inside(row["ability_supplement"]) if row["ability_supplement"] else None) for row in rows]
    return jobs[:limit]


def has_data():
    """Tells whether the match files are here. Some of them missing is an error, all of them missing is not."""
    if not (DATA_DIR / "val" / "series.csv").exists():
        return False
    files = [path for _, *paths in series_jobs() for path in paths if path]
    missing = [path for path in files if not path.is_file()]
    if missing and len(missing) < len(files):
        raise SystemExit(f"{len(missing)} of {len(files)} match files are missing, such as {missing[0]}. Restore them and run this again.")
    return bool(files) and not missing
