import argparse
import bisect
import hashlib
import json
import os
import shutil
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

from tells.config import CACHE_DIR, ROOT
from tells.feed import read_lines, seconds
from tells.lock import alone
from tells.manifest import series_jobs
from tells.replay import replays

TABLES = ("games", "rounds", "players", "positions", "kills", "revives", "casts", "items", "checks", "dropped")
SOURCES = ("feed.py", "replay.py", "extract.py")


def fingerprint(series_id, *inputs):
    """Names the series, the extraction code and the exact contents of the files it is made from."""
    digest = hashlib.sha256(f"{series_id}:".encode())
    for name in SOURCES:
        digest.update((ROOT / "tells" / name).read_bytes())
    for path in inputs:
        if path:
            with open(path, "rb") as file:
                digest.update(f"{path.name}:{hashlib.file_digest(file, 'sha256').hexdigest()}".encode())
    return digest.hexdigest()


def written(out_dir, series_id):
    """Hashes every table file that exists for one series."""
    return {path.parent.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(out_dir.glob(f"*/{series_id}.parquet"))}


def finish(out_dir, series_id, inputs):
    (out_dir / f"{series_id}.done").write_text(json.dumps({"inputs": inputs, "files": written(out_dir, series_id)}))


def finished(out_dir, series_id):
    """Returns the inputs a series was made from, or nothing when its files are not the ones it wrote."""
    try:
        marker = json.loads((out_dir / f"{series_id}.done").read_text())
        return marker["inputs"] if marker["files"] == written(out_dir, series_id) else None
    except (FileNotFoundError, ValueError, KeyError, TypeError):
        return None


def supplement_index(path):
    matched, extra = {}, []
    if path is None:
        return matched, extra
    for cast in read_lines(path):
        if cast["in_grid"]:
            matched[cast["grid_event_id"]] = cast
        else:
            extra.append(cast)
    return matched, extra


def best_frame(cast):
    if cast["quality"] in ("ok", "missing_after") and cast.get("interpolated"):
        return cast["interpolated"]
    frames = [f for f in (cast.get("frame_before"), cast.get("frame_after")) if f]
    near = min(frames, key=lambda f: abs(f["offset_ms"]), default=None)
    return near if near and abs(near["offset_ms"]) <= 1200 else None


def aimed(cast):
    frame = best_frame(cast) if cast else None
    if not frame:
        return {}
    return {
        "x": frame["position"]["x"], "y": frame["position"]["y"],
        "vx": frame["view"]["x"], "vy": frame["view"]["y"],
    }


def problem(r):
    if r.live is None:
        return "no full state at barrier drop"
    if r.winner is None:
        return "no winner"
    if len(r.players) != 10:
        return f"{len(r.players)} players"
    return None


def usable(r):
    return problem(r) is None


def round_rows(r, matched):
    key = {"game": r.game, "round": r.number}
    sides = {p["side"]: p["team"] for p in r.players}
    plant = r.plant or {}

    def timed(rows):
        return [key | {"t": row["at"] - r.live} | {k: v for k, v in row.items() if k != "at"} for row in rows]

    casts = []
    for row in timed(r.casts):
        event = row.pop("event")
        casts.append(row | {"vx": None, "vy": None, "in_feed": True} | aimed(matched.get(event)))
    return {
        "rounds": [key | {
            "attack": sides.get("attacker"), "defense": sides.get("defender"),
            "winner": r.winner, "win_type": r.win_type, "length": r.ended - r.live,
            "plant_t": plant["at"] - r.live if plant else None,
            "planter": plant.get("player"), "plant_x": plant.get("x"), "plant_y": plant.get("y"),
        }],
        "players": [key | {k: v for k, v in p.items() if k != "charges"} | {"charges": str(p["charges"])}
                    for p in r.players],
        "positions": timed(r.positions),
        "kills": timed(r.kills),
        "revives": timed(r.revives),
        "casts": casts,
        "items": timed(r.items),
    }


def extra_casts(extra, rounds):
    ordered = sorted(rounds, key=lambda r: r.started)
    starts = [r.started for r in ordered]
    for cast in extra:
        at = seconds(cast["occurred_at"])
        i = bisect.bisect_right(starts, at) - 1
        if i < 0 or ordered[i].game != cast["game_id"] or at > ordered[i].ended:
            continue
        if any(low <= at <= high for low, high in ordered[i].undone):
            continue
        yield {
            "game": ordered[i].game, "round": ordered[i].number, "t": at - ordered[i].live,
            "player": cast["player_id"], "ability": cast["ability"], "in_feed": False,
        } | (aimed(cast) or {"x": None, "y": None, "vx": None, "vy": None})


def official_checks(replay, rounds):
    ours = {}
    for r in rounds:
        for kill in r.kills:
            if kill["kind"] == "kill":
                ours[(r.game, kill["killer"])] = ours.get((r.game, kill["killer"]), 0) + 1
    wins = {}
    for r in rounds:
        wins[(r.game, r.winner)] = wins.get((r.game, r.winner), 0) + 1
    for game in (replay.final_state or {}).get("games") or []:
        for team in game["teams"]:
            yield {"game": game["id"], "kind": "score", "who": team["id"],
                   "official": team["score"], "ours": wins.get((game["id"], team["id"]), 0)}
            for player in team["players"]:
                yield {"game": game["id"], "kind": "kills", "who": player["id"],
                       "official": player["kills"], "ours": ours.get((game["id"], player["id"]), 0)}


def extract_series(feed_path, supplement_path):
    matched, extra = supplement_index(supplement_path)
    rows = {name: [] for name in TABLES}
    for number, replay in enumerate(replays(read_lines(feed_path)), 1):
        rounds = [r for r in replay.rounds.values() if usable(r)]
        session = {name: [] for name in TABLES}
        session["dropped"] = [{"game": r.game, "round": r.number, "reason": problem(r)}
                              for r in replay.rounds.values() if not usable(r)]
        valid = bool(replay.valid)
        for r in rounds:
            for name, new in round_rows(r, matched).items():
                session[name].extend(new)
        session["casts"].extend(extra_casts(extra, rounds))
        session["checks"].extend(official_checks(replay, rounds))
        for game, info in replay.games.items():
            low, high = info["bounds"]["min"], info["bounds"]["max"]
            session["games"].append({
                "game": game, "map": info["map"], "patch": info["patch"],
                "min_x": low["x"], "min_y": low["y"], "max_x": high["x"], "max_y": high["y"],
            })
        for name in TABLES:
            rows[name].extend({"session": number, "valid": valid} | row for row in session[name])
    return rows


def prepare_one(series_id, feed_path, supplement_path, out_dir, staging):
    """Extracts one series into a private folder and returns its inputs, or nothing when it is already done."""
    current = fingerprint(series_id, feed_path, supplement_path)
    if finished(out_dir, series_id) == current:
        return None
    folder = staging / series_id
    folder.mkdir(parents=True)
    for name, rows in extract_series(feed_path, supplement_path).items():
        if rows:
            frame = pd.DataFrame(rows)
            frame.insert(0, "series", series_id)
            frame.to_parquet(folder / f"{name}.parquet", index=False)
    return current


def publish(series_id, inputs, out_dir, staging):
    """Moves a finished series into place. Only the process that holds the writer lock may do this."""
    (out_dir / f"{series_id}.done").unlink(missing_ok=True)
    for name in TABLES:
        target, fresh = out_dir / name / f"{series_id}.parquet", staging / series_id / f"{name}.parquet"
        target.unlink(missing_ok=True)
        if fresh.exists():
            fresh.replace(target)
    finish(out_dir, series_id, inputs)
    shutil.rmtree(staging / series_id, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description="Extract rounds from the match feeds into .cache")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    args = parser.parse_args()
    with alone("writer"):
        failed = extract_all(args.limit, args.workers)
    raise SystemExit(bool(failed))


def extract_all(limit, workers):
    out_dir = CACHE_DIR / "tables"
    for name in TABLES:
        (out_dir / name).mkdir(parents=True, exist_ok=True)
    began, failed, room = time.time(), [], CACHE_DIR / "staging"
    shutil.rmtree(room, ignore_errors=True)
    room.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=room, ignore_cleanup_errors=True) as private, ProcessPoolExecutor(workers) as pool:
        staging = Path(private)
        jobs = {pool.submit(prepare_one, *job, out_dir, staging): job[0] for job in series_jobs(limit)}
        for n, future in enumerate(as_completed(jobs), 1):
            problem = future.exception()
            if not problem and future.result():
                try:
                    publish(jobs[future], future.result(), out_dir, staging)
                except OSError as error:
                    problem = error
            if problem:
                failed.append((jobs[future], repr(problem)))
            if n % 100 == 0 or n == len(jobs):
                print(f"{n}/{len(jobs)} series, {time.time() - began:.0f}s, {len(failed)} failed", flush=True)
    for series_id, error in failed:
        print(series_id, error)
    return failed


if __name__ == "__main__":
    main()
