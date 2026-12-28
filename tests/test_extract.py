import os
import signal
import subprocess
import sys
import time

import pytest

from tells import extract, manifest
from tells.config import ROOT


def listed(tmp_path, monkeypatch, *series):
    (tmp_path / "val").mkdir()
    rows = "".join(f"{name},val/feed.jsonl.zst,\n" for name in series)
    (tmp_path / "val" / "series.csv").write_text(f"series_id,file,ability_supplement\n{rows}", encoding="utf-8")
    monkeypatch.setattr(manifest, "DATA_DIR", tmp_path)


@pytest.mark.parametrize("name", ["../../outside", "..\\outside", "C:/outside", "a/b", "..", "", "12\n", "NUL", "com1"])
def test_a_series_id_that_is_not_a_plain_name_stops_before_any_work(tmp_path, monkeypatch, name):
    listed(tmp_path, monkeypatch, "123", f'"{name}"')
    with pytest.raises(ValueError, match="file name"):
        extract.series_jobs()


def test_plain_series_ids_are_listed(tmp_path, monkeypatch):
    listed(tmp_path, monkeypatch, "123", "abc_4-5")
    assert [job[0] for job in extract.series_jobs()] == ["123", "abc_4-5"]


@pytest.mark.parametrize("names", [("123", "123"), ("abc", "ABC")])
def test_two_series_never_share_their_files(tmp_path, monkeypatch, names):
    listed(tmp_path, monkeypatch, *names)
    with pytest.raises(ValueError, match="listed twice"):
        extract.series_jobs()


@pytest.mark.parametrize("name", ["../outside", "val/../../outside", "..\\outside", "C:/outside", "C:outside", "/outside", "\\\\server\\share\\feed", "//server/share/feed", ""])
def test_listed_files_stay_inside_the_data_folder(tmp_path, monkeypatch, name):
    monkeypatch.setattr(manifest, "DATA_DIR", tmp_path)
    assert manifest.inside("val/feed.zst") == tmp_path / "val" / "feed.zst"
    with pytest.raises(ValueError, match="data folder"):
        manifest.inside(name)


def test_the_series_list_itself_must_be_inside_the_data_folder(tmp_path, monkeypatch):
    listed(tmp_path, monkeypatch, "1")
    data = tmp_path / "data"
    data.mkdir()
    try:
        (data / "val").symlink_to(tmp_path / "val", target_is_directory=True)
    except OSError:
        pytest.skip("this account can't make links")
    monkeypatch.setattr(manifest, "DATA_DIR", data)
    for read in (manifest.has_data, manifest.series_jobs):
        with pytest.raises(ValueError, match="data folder"):
            read()


def test_a_listed_ability_file_that_is_missing_stops_the_series(tmp_path):
    feed = tmp_path / "feed"
    feed.touch()
    with pytest.raises(FileNotFoundError, match="gone"):
        extract.prepare_one("s", feed, tmp_path / "gone", tmp_path, tmp_path / "staging")
    with pytest.raises(FileNotFoundError, match="gone"):
        extract.supplement_index(tmp_path / "gone")
    assert not (tmp_path / "s.done").exists()


def test_the_match_files_are_all_here_or_all_gone(tmp_path, monkeypatch):
    listed(tmp_path, monkeypatch, "1")
    rows = "series_id,file,ability_supplement\n1,val/a,val/b\n2,val/c,\n"
    (tmp_path / "val" / "series.csv").write_text(rows, encoding="utf-8")
    assert not manifest.has_data()
    for name in "ab":
        (tmp_path / "val" / name).touch()
    with pytest.raises(SystemExit, match="1 of 3 match files are missing"):
        manifest.has_data()
    (tmp_path / "val" / "c").touch()
    assert manifest.has_data()


SLOW = """
import os, sys, time
from pathlib import Path
from tells import extract, manifest
folder = Path(sys.argv[1])
def slow(*_):
    (folder / "pid.new").write_text(str(os.getpid()))
    (folder / "pid.new").replace(folder / "worker")
    while not (folder / "release").exists():
        time.sleep(0.05)
    return {"kills": [{"t": 1}]}
extract.extract_series, extract.CACHE_DIR, manifest.DATA_DIR = slow, folder, folder
if __name__ == "__main__":
    extract.extract_all(None, 1)
"""


def appears(find, seconds=20):
    until = time.time() + seconds
    while not (found := find()) and time.time() < until:
        time.sleep(0.05)
    return found


def test_a_worker_that_outlives_its_run_changes_no_shared_file(tmp_path, monkeypatch):
    listed(tmp_path, monkeypatch, "1")
    (tmp_path / "val" / "feed.jsonl.zst").touch()
    script = tmp_path / "slow.py"
    script.write_text(SLOW, encoding="utf-8")
    run = subprocess.Popen([sys.executable, str(script), str(tmp_path)], env=os.environ | {"PYTHONPATH": str(ROOT)}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    worker = tmp_path / "worker"
    try:
        assert appears(worker.exists)
        run.kill()
        run.wait(10)
        (tmp_path / "release").touch()
        assert appears(lambda: list((tmp_path / "staging").rglob("kills.parquet")))
        time.sleep(0.5)
        assert [path for path in (tmp_path / "tables").rglob("*") if path.is_file()] == []
    finally:
        run.kill()
        if worker.exists():
            try:
                os.kill(int(worker.read_text()), signal.SIGTERM)
            except OSError:
                pass


def test_a_finished_run_publishes_its_tables_and_leaves_no_staging(tmp_path, monkeypatch):
    listed(tmp_path, monkeypatch, "1")
    (tmp_path / "val" / "feed.jsonl.zst").touch()
    (tmp_path / "release").touch()
    script = tmp_path / "slow.py"
    script.write_text(SLOW, encoding="utf-8")
    subprocess.run([sys.executable, str(script), str(tmp_path)], env=os.environ | {"PYTHONPATH": str(ROOT)}, check=True, timeout=60, stdout=subprocess.DEVNULL)
    assert [path.name for path in (tmp_path / "tables").rglob("*") if path.is_file()] == ["1.done", "1.parquet"]
    assert list((tmp_path / "staging").iterdir()) == []
