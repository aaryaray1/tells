import pytest

from tells import extract


def listed(tmp_path, monkeypatch, *series):
    (tmp_path / "val").mkdir()
    rows = "".join(f"{name},val/feed.jsonl.zst,\n" for name in series)
    (tmp_path / "val" / "series.csv").write_text(f"series_id,file,ability_supplement\n{rows}", encoding="utf-8")
    monkeypatch.setattr(extract, "DATA_DIR", tmp_path)


@pytest.mark.parametrize("name", ["../../outside", "..\\outside", "C:/outside", "a/b", "..", "", "12\n"])
def test_a_series_id_that_is_not_a_plain_name_stops_before_any_work(tmp_path, monkeypatch, name):
    listed(tmp_path, monkeypatch, "123", f'"{name}"')
    with pytest.raises(ValueError, match="file name"):
        next(extract.series_jobs())


def test_plain_series_ids_are_listed(tmp_path, monkeypatch):
    listed(tmp_path, monkeypatch, "123", "abc_4-5")
    assert [job[0] for job in extract.series_jobs()] == ["123", "abc_4-5"]
