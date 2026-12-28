import json

import duckdb
import pytest

from tells import results


@pytest.fixture
def con():
    with duckdb.connect() as con:
        con.execute("create table build_info as select 'first' as generation")
        yield con


def test_a_saved_result_belongs_to_one_build(con, tmp_path):
    assert results.current(con, "mirror", tmp_path) is None
    results.save(con, "mirror", {"a": 1, "cutoffs": {}, "metrics": {}}, tmp_path)
    results.save(con, "mirror", {"a": 2, "cutoffs": {}, "metrics": {}}, tmp_path)
    assert results.current(con, "mirror", tmp_path)["a"] == 2
    assert len(list(tmp_path.iterdir())) == 1
    con.execute("update build_info set generation = 'second'")
    assert results.current(con, "mirror", tmp_path) is None


def test_results_without_a_known_build_are_ignored(con, tmp_path):
    (tmp_path / "site_test.json").write_text(json.dumps({"a": 1}), encoding="utf-8")
    assert results.current(con, "sites", tmp_path) is None
    results.save(con, "sites", {"cutoffs": {}, "leagues": {}}, tmp_path)
    con.execute("drop table build_info")
    assert results.current(con, "sites", tmp_path) is None


def test_a_result_that_is_not_a_number_is_refused(con, tmp_path):
    with pytest.raises(ValueError, match="JSON"):
        results.save(con, "habits", {part: {} for part in results.PARTS["habits"]} | {"a": float("nan")}, tmp_path)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("text", ["", '{"version": ', "[]", "null"])
def test_a_damaged_result_counts_as_missing(con, tmp_path, text):
    (tmp_path / results.FILES["habits"][0]).write_text(text, encoding="utf-8")
    assert results.current(con, "habits", tmp_path) is None


@pytest.mark.parametrize("name", results.FILES)
def test_a_result_damaged_anywhere_counts_as_missing(con, tmp_path, name):
    results.save(con, name, {part: {} for part in results.PARTS[name]} | {"weights": {"placeable": {"VCT": 4.0}}}, tmp_path)
    assert results.current(con, name, tmp_path)["weights"] == {"placeable": {"VCT": 4.0}}
    path = tmp_path / results.FILES[name][0]
    saved = json.loads(path.read_text(encoding="utf-8"))
    for damaged in (saved | {"weights": {"placeable": None}}, {k: v for k, v in saved.items() if k != "cutoffs"}, saved | {"seal": None}):
        path.write_text(json.dumps(damaged), encoding="utf-8")
        assert results.current(con, name, tmp_path) is None


@pytest.mark.parametrize("name", results.FILES)
def test_an_incomplete_result_is_refused_even_with_a_valid_seal(con, tmp_path, name):
    for part in results.PARTS[name]:
        lacking = {p: {} for p in results.PARTS[name] if p != part}
        with pytest.raises(ValueError, match="missing"):
            results.save(con, name, lacking, tmp_path)
        plain = lacking | {"version": results.version(con, name)}
        (tmp_path / results.FILES[name][0]).write_text(json.dumps(plain | {"seal": results.seal(plain)}), encoding="utf-8")
        assert results.current(con, name, tmp_path) is None
