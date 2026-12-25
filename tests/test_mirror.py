import duckdb
import pandas as pd
import pytest

from tells import mirror
from tells.scout import Filters

KEY = "series varchar, session bigint, game varchar, round bigint"
US, THEM = ("u1", "u2"), ("t1", "t2")


def database(event="VCT"):
    con = duckdb.connect()
    con.execute(f"create table kills({KEY}, t double, kind varchar, killer varchar, victim varchar, vx double, vy double)")
    con.execute(f"""create table player_rounds({KEY}, player varchar, name varchar, team varchar, map varchar, side varchar,
                    agent varchar, patch varchar, composition varchar, began timestamptz, event varchar)""")
    con.execute(f"create table casts({KEY}, player varchar, ability varchar, t double)")
    con.execute(f"create table charges({KEY}, player varchar, ability varchar, held int)")
    for player, team in (*((p, "us") for p in US), *((p, "them") for p in THEM)):
        con.execute("insert into player_rounds values ('s',1,'1',1,?,?,?,'m',?,'a','1','a','2026-01-01',?)",
                    (player, player, team, "attacker" if team == "us" else "defender", event))
    return con


def kill(con, t, killer, victim, kind="kill"):
    con.execute("insert into kills values ('s',1,'1',1,?,?,?,?,10,10)", (t, kind, killer, victim))


@pytest.mark.parametrize(("answers", "untraded"), [
    ([(35, "u2", "t1")], False),
    ([(35.1, "u2", "t1")], True),
    ([(32, "u2", "t2")], True),
    ([(29, "u2", "t1")], True),
    ([(32, "t2", "t1", "teamkill")], True),
])
def test_a_trade_needs_a_teammate_to_kill_the_killer_in_time(answers, untraded):
    con = database()
    kill(con, 30, "t1", "u1")
    for answer in answers:
        kill(con, *answer)
    table = mirror.load(con)["untraded"]
    assert bool(table[table.player == "u1"].bad.iloc[0]) is untraded


def test_early_means_before_twenty_seconds():
    con = database()
    kill(con, 19.9, "t1", "u1")
    kill(con, 20, "t1", "u2")
    table = mirror.load(con)["early"].set_index("player")
    assert (table.bad["u1"], table.bad["u2"]) == (1, 0)


@pytest.mark.parametrize(("thrown", "unused"), [(None, True), (-3, True), (10, False), (31, True)])
def test_unused_means_held_at_the_barrier_and_not_cast_before_death(thrown, unused):
    con = database()
    kill(con, 30, "t1", "u1")
    con.execute("insert into charges values ('s',1,'1',1,'u1','paranoia',1), ('s',1,'1',1,'u1','updraft',0),"
                " ('s',1,'1',1,'u1','dark-cover',2)")
    if thrown is not None:
        con.execute("insert into casts values ('s',1,'1',1,'u1','paranoia',?)", (thrown,))
    table = mirror.load(con)["unused"]
    assert list(table.ability) == ["paranoia"]
    assert bool(table.bad.iloc[0]) is unused


def frame(*groups):
    rows = [{"team": team, "group": "g", "series": series, "session": 1, "game": "1", "bad": float(i < bad),
             "began": pd.Timestamp(day, tz="UTC")}
            for team, series, day, bad, n in groups for i in range(n)]
    return mirror.with_peers(pd.DataFrame(rows))


def test_peers_leave_out_the_team_itself():
    table = frame(("us", "a", "2026-01-01", 10, 10), ("them", "a", "2026-01-01", 1, 4))
    assert set(table[table.team == "us"].peers) == {0.25}
    assert set(table[table.team == "them"].peers) == {1.0}


def test_peers_come_from_the_same_league():
    con = database("VCT")
    con.execute("insert into player_rounds values ('g',1,'1',1,'g1','g1','gc','m','attacker','a','1','a','2026-01-01',"
                "'Game Changers NA'), ('g',1,'1',1,'h1','h1','gc2','m','defender','a','1','a','2026-01-01','Game Changers NA')")
    kill(con, 5, "t1", "u1")
    con.execute("insert into kills values ('g',1,'1',1,5,'kill','h1','g1',10,10)")
    table = mirror.load(con)["early"]
    assert set(table.league) == {"VCT", "Game Changers"}
    assert table.peers.isna().all()


def test_a_group_nobody_else_played_has_no_peers():
    table = frame(("us", "a", "2026-01-01", 1, 2))
    assert table.peers.isna().all()


@pytest.mark.parametrize(("bad", "verdict"), [(18, "worse"), (10, "level"), (2, "better")])
def test_verdict_follows_the_interval(bad, verdict):
    groups = [("us", s, "2026-01-01", bad + d, 20) for s, d in (("a", -1), ("b", 0), ("c", 1), ("d", 0))]
    table = frame(*groups, ("them", "z", "2026-01-01", 50, 100))
    assert mirror.compare(table[table.team == "us"])["verdict"] == verdict


def test_few_series_never_earn_a_verdict():
    table = frame(("us", "a", "2026-01-01", 50, 50), ("them", "z", "2026-01-01", 0, 50))
    result = mirror.compare(table[table.team == "us"])
    assert (result["verdict"], result["hits"], result["chances"], result["maps"]) == ("thin", 50, 50, 1)
    assert mirror.compare(table.iloc[:0])["verdict"] == "thin"


def test_persistence_keeps_the_two_halves_apart():
    groups = []
    for i in range(10):
        groups += [(f"t{i}", f"a{i}", "2026-01-01", i, 10), (f"t{i}", f"b{i}", "2026-03-01", i, 10)]
    cut = pd.Timestamp("2026-02-01", tz="UTC")
    same = mirror.persistence(frame(*groups), cut, least=10)
    assert (same["teams"], round(same["correlation"], 6)) == (10, 1)
    flipped = [(t, s, day, 9 - bad if day > "2026-02" else bad, n) for t, s, day, bad, n in groups]
    assert mirror.persistence(frame(*flipped), cut, least=10)["correlation"] == pytest.approx(-1)
    assert mirror.persistence(frame(*groups[:6]), cut, least=10) is None


def test_report_respects_filters_but_compares_across_maps():
    con = database()
    kill(con, 30, "t1", "u1")
    tables = mirror.load(con)
    con.execute("alter table player_rounds add column won boolean")
    result = mirror.report(con, tables, Filters("us", "elsewhere"))
    assert result["metrics"][0]["here"]["chances"] == 0
    assert [m["metric"] for m in result["metrics"]] == list(mirror.METRICS)
