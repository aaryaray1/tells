import pytest

from tells import extract, manifest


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


def test_a_listed_ability_file_that_is_missing_stops_the_series(tmp_path):
    feed = tmp_path / "feed"
    feed.touch()
    with pytest.raises(FileNotFoundError, match="gone"):
        extract.run_one("s", feed, tmp_path / "gone", tmp_path)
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
