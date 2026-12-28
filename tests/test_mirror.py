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
    con.execute(f"create table revives({KEY}, player varchar, t double)")
    con.execute(f"create table charges({KEY}, player varchar, ability varchar, held int)")
    for player, team in (*((p, "us") for p in US), *((p, "them") for p in THEM)):
        con.execute("insert into player_rounds values ('s',1,'1',1,?,?,?,'m',?,'a','1','a','2026-01-01',?)",
                    (player, player, team, "attacker" if team == "us" else "defender", event))
    con.execute("create view round_info as select distinct series, session, game, round, map, began, event from player_rounds")
    return con


def kill(con, t, killer, victim, kind="kill"):
    con.execute("insert into kills values ('s',1,'1',1,?,?,?,?,10,10)", (t, kind, killer, victim))


@pytest.mark.parametrize(("answers", "untraded"), [
    ([(35, "u2", "t1")], False),
    ([(35.1, "u2", "t1")], True),
    ([(32, "u2", "t2")], True),
    ([(29, "u2", "t1")], True),
    ([(32, "t2", "t1", "teamkill")], True),
    ([(31, "u1", "t1")], True),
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


@pytest.mark.parametrize(("thrown", "unused"), [(None, True), (-3, True), (10, False), (31, False)])
def test_unused_means_held_at_the_barrier_and_never_cast(thrown, unused):
    con = database()
    kill(con, 30, "t1", "u1")
    con.execute("insert into charges values ('s',1,'1',1,'u1','paranoia',1), ('s',1,'1',1,'u1','updraft',0),"
                " ('s',1,'1',1,'u1','dark-cover',2)")
    if thrown is not None:
        con.execute("insert into casts values ('s',1,'1',1,'u1','paranoia',?)", (thrown,))
    table = mirror.load(con)["unused"]
    assert list(table.ability) == ["paranoia"]
    assert bool(table.bad.iloc[0]) is unused


def test_an_ability_held_in_twos_is_left_out():
    con = database()
    kill(con, 30, "t1", "u1")
    con.execute("insert into charges values ('s',1,'1',1,'u1','paranoia',2), ('s',1,'1',1,'u1','undercut',1)")
    assert mirror.load(con)["unused"].empty


def test_a_revived_player_loses_an_ability_once():
    con = database()
    kill(con, 10, "t1", "u1")
    kill(con, 30, "t2", "u1")
    con.execute("insert into charges values ('s',1,'1',1,'u1','paranoia',1)")
    assert list(mirror.load(con)["unused"].bad) == [1]
    con.execute("insert into casts values ('s',1,'1',1,'u1','paranoia',20)")
    assert list(mirror.load(con)["unused"].bad) == [0]


def test_a_player_revived_after_the_last_death_lost_nothing_at_death():
    con = database()
    kill(con, 10, "t1", "u1")
    con.execute("insert into charges values ('s',1,'1',1,'u1','paranoia',1)")
    con.execute("insert into revives values ('s',1,'1',1,'u1',15)")
    assert mirror.load(con)["unused"].empty
    kill(con, 30, "t1", "u1")
    assert list(mirror.load(con)["unused"].bad) == [1]


def test_any_death_can_be_early_but_only_enemy_kills_can_be_traded():
    con = database()
    kill(con, 12, "u2", "u1", "teamkill")
    kill(con, 13, "u2", "u2", "self")
    tables = mirror.load(con)
    assert (len(tables["early"]), len(tables["untraded"])) == (2, 0)


ANY = {"least": 1, "matches": 1}


def frame(*groups):
    rows = [{"team": team, "group": team if team == "alone" else "g", "league": "VCT", "round": i, "series": series,
             "session": 1, "game": "1", "bad": float(i < bad), "series_began": pd.Timestamp(day, tz="UTC"),
             "series_ended": pd.Timestamp(day, tz="UTC")}
            for team, series, day, bad, n in groups for i in range(n)]
    return mirror.prepare(pd.DataFrame(rows), **ANY)


def peers(bad, series=10):
    return [("them", f"z{i}", "2026-01-01", bad, 20) for i in range(series)]


def verdict_of(*groups, team="us"):
    table = frame(*groups)
    return mirror.compare(table, table[table.team == team])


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
    assert verdict_of(*groups, *peers(10))["verdict"] == verdict


def test_too_few_peers_never_earn_a_verdict():
    us = [("us", s, "2026-01-01", 10, 20) for s in "abc"]
    assert verdict_of(*us, ("them", "z", "2026-01-01", 0, 1))["verdict"] == "thin"
    assert verdict_of(*us, ("them", "z", "2026-01-01", 0, 200))["verdict"] == "thin"


def test_disagreeing_peers_widen_the_interval():
    us = [("us", s, "2026-01-01", 10, 20) for s in "abcd"]
    steady = verdict_of(*us, *peers(5, 6))
    mixed = verdict_of(*us, *peers(0, 3), *[("them", f"y{i}", "2026-01-01", 10, 20) for i in range(3)])
    assert steady["peers"] == mixed["peers"]
    assert mixed["high"] - mixed["low"] > steady["high"] - steady["low"]


def test_deaths_nobody_else_can_match_still_count():
    result = verdict_of(("alone", "a", "2026-01-01", 2, 2), team="alone")
    assert (result["hits"], result["chances"], result["matched"]["chances"], result["peers"]) == (2, 2, 0, None)


def test_a_thin_peer_group_is_left_out():
    groups = [("them", f"z{i}", "2026-01-01", 1, 4) for i in range(5)]
    table = frame(("us", "a", "2026-01-01", 1, 4), *groups).drop(columns="peers")
    assert mirror.prepare(table, least=20, matches=5).query("team == 'us'").peers.notna().all()
    assert mirror.prepare(table, least=21, matches=5).query("team == 'us'").peers.isna().all()
    assert mirror.prepare(table, least=20, matches=6).query("team == 'us'").peers.isna().all()
    shared = frame(("us", "a", "2026-01-01", 1, 4), ("us", "b", "2026-01-01", 1, 4), ("them", "a", "2026-01-01", 1, 20))
    assert mirror.prepare(shared.drop(columns="peers"), least=1, matches=2).query("team == 'us'").peers.isna().all()


def test_a_shared_series_gets_one_weight_on_both_sides():
    swings = list(zip("abcde", (0, 5, 10, 15, 20), strict=True))
    groups = [(team, s, "2026-01-01", bad + (2 if team == "us" else 0), 40) for s, bad in swings for team in ("us", "them")]
    result = verdict_of(*groups)
    assert (result["low"], result["high"]) == pytest.approx((0.05, 0.05))


def test_breakdowns_compare_only_matched_chances():
    table = frame(("alone", "a", "2026-01-01", 20, 20), ("us", "b", "2026-01-01", 2, 10), *peers(10)).replace({"team": {"alone": "us"}})
    result = mirror.brief(table, table[table.team == "us"])
    assert (result["rate"], result["matched"]["rate"], result["peers"]) == pytest.approx((22 / 30, 0.2, 0.5))


def test_few_series_never_earn_a_verdict():
    table = frame(("us", "a", "2026-01-01", 50, 50), ("them", "z", "2026-01-01", 0, 50))
    result = mirror.compare(table, table[table.team == "us"])
    assert (result["others"]["chances"], result["others"]["rounds"], result["others"]["maps"]) == (50, 50, 1)
    assert (result["verdict"], result["hits"], result["chances"], result["maps"]) == ("thin", 50, 50, 1)
    assert mirror.compare(table, table.iloc[:0])["verdict"] == "thin"


def test_persistence_keeps_the_two_halves_apart():
    groups = []
    for i in range(10):
        groups += [(f"t{i}", f"a{i}", "2026-01-01", i, 10), (f"t{i}", f"b{i}", "2026-03-01", i, 10)]
    cut = pd.Timestamp("2026-02-01", tz="UTC")
    same = mirror.persistence(frame(*groups), cut, least=10, matches=1)
    assert (same["teams"], round(same["correlation"], 6), same["leagues"]) == (10, 1, ["VCT"])
    assert (same["earlier"]["series"], same["later"]["chances"]) == (10, 100)
    level = [(t, s, day, 5, n) for t, s, day, _, n in groups]
    assert mirror.persistence(frame(*level), cut, least=10, matches=1) is None
    flipped = [(t, s, day, 9 - bad if day > "2026-02" else bad, n) for t, s, day, bad, n in groups]
    assert mirror.persistence(frame(*flipped), cut, least=10, matches=1)["correlation"] == pytest.approx(-1)
    assert mirror.persistence(frame(*groups[:6]), cut, least=10, matches=1) is None


def test_one_unusual_team_is_not_enough_evidence_that_weaknesses_last():
    groups = []
    for i in range(8):
        bad = 9 if i == 0 else 2
        groups += [(f"t{i}", f"a{i}", "2026-01-01", bad, 10), (f"t{i}", f"b{i}", "2026-03-01", bad, 10)]
    found = mirror.persistence(frame(*groups), pd.Timestamp("2026-02-01", tz="UTC"), least=10, matches=1)
    assert found["correlation"] == pytest.approx(1)
    assert found["low"] == 0


def test_one_team_that_shapes_everyone_elses_peers_is_not_enough_either():
    cut = pd.Timestamp("2026-02-01", tz="UTC")
    groups = [(f"t{i}", f"{half}{i}", day, 0 if i == 7 else 5 * (i + 1), 10 * (i + 1))
              for i in range(8) for half, day in (("a", "2026-01-01"), ("b", "2026-03-01"))]
    found = mirror.persistence(frame(*groups), cut, least=10, matches=1)
    assert found["low"] > 0 and found["behind"]["low"] > 0
    assert found["weakest"] == 0
    spread = [(team, series, day, int(team[1:]), 10) for team, series, day, *_ in groups]
    assert mirror.persistence(frame(*spread), cut, least=10, matches=1)["weakest"] > 0


def test_each_league_is_checked_from_its_own_date():
    groups = [(f"t{i}", f"{half}{i}", day, i, 10) for i in range(10) for half, day in (("a", "2026-01-01"), ("b", "2026-03-01"))]
    vct = frame(*groups)
    table = pd.concat([vct, vct.assign(league="Game Changers")], ignore_index=True)
    cuts = {"VCT": pd.Timestamp("2026-02-01", tz="UTC"), "Game Changers": pd.Timestamp("2026-06-01", tz="UTC")}
    found = mirror.by_league(table, cuts, least=10, matches=1)
    assert {league: test["leagues"] for league, test in found.items()} == {"VCT": ["VCT"]}


def test_series_dates_come_from_every_round_not_only_deaths():
    con = database()
    con.execute("insert into player_rounds select * replace ('2' as game, timestamptz '2026-01-02' as began) from player_rounds")
    con.execute("insert into kills values ('s',1,'2',1,5,'kill','t1','u1',10,10)")
    row = mirror.load(con)["early"].iloc[0]
    assert (row.series_ended - row.series_began).days == 1


def test_report_respects_filters_but_compares_across_maps():
    con = database()
    kill(con, 30, "t1", "u1")
    tables = mirror.load(con)
    con.execute("alter table player_rounds add column won boolean")
    result = mirror.report(con, tables, Filters("us", "elsewhere"))
    assert result["metrics"][0]["here"]["chances"] == 0
    assert [m["metric"] for m in result["metrics"]] == list(mirror.METRICS)


def test_a_weakness_that_every_team_lost_does_not_count_as_lasting():
    earlier = [0.1 * i for i in range(1, 9)]
    later = frame(*((i, f"s{i}", "2026-01-01", 1, 10) for i in range(-2, 8)))
    kept = pd.DataFrame({"earlier": earlier, "later": [e / 2 for e in earlier]})
    found = mirror.still_behind(kept, later)
    assert found["low"] > 0
    assert (found["teams"], found["series"], found["chances"]) == (8, 8, 80)
    gone = pd.DataFrame({"earlier": earlier, "later": [e - 2 for e in earlier]})
    assert mirror.still_behind(gone, later)["high"] < 0
    assert mirror.still_behind(kept.assign(earlier=-kept.earlier), later) is None
