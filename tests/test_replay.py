import os
from datetime import UTC, datetime

import pytest

from tells import extract
from tells.extract import extra_casts, fingerprint, problem, round_rows, usable
from tells.replay import Replay, primary_weapon, replays


def stamp(t):
    return datetime.fromtimestamp(1_700_000_000 + t, UTC).isoformat()


def player(who, team, x=0.0, y=0.0):
    return {
        "id": who, "name": who, "position": {"x": x, "y": y}, "character": {"id": "jett"},
        "inventory": {"items": [{"name": "Classic"}, {"name": "Operator"}]}, "abilities": [],
        "money": 100, "loadoutValue": 4700, "currentArmor": 50,
    }


def full_state():
    teams = [
        {"id": team, "side": side, "score": 0, "players": [player(f"{team}{i}", team) for i in range(5)]}
        for team, side in (("A", "attacker"), ("B", "defender"))
    ]
    bounds = {"min": {"x": 0, "y": 0}, "max": {"x": 1, "y": 1}}
    return {"games": [{"id": "g1", "map": {"name": "ascent", "bounds": bounds}, "teams": teams}]}


class Feed:
    def __init__(self):
        self.replay, self.n = Replay(), 0

    def send(self, t, kind, actor=None, target=None, state=None, full=False):
        self.n += 1
        event = {"id": f"e{self.n}", "type": kind, "actor": actor, "target": target,
                 "seriesState": state, "includesFullState": full}
        self.replay.feed({"occurredAt": stamp(t), "events": [event]})

    def round(self, number, t, undo=False):
        kind = "game-!started-round" if undo else "game-started-round"
        self.send(t, kind, {"id": "g1"}, {"id": f"r{number}", "state": {"sequenceNumber": number}})

    def live(self, t):
        self.send(t, "round-ended-freezetime", state=full_state(), full=True)

    def kill(self, t, killer="A0", victim="B0", undo=False):
        actor = {"id": killer, "state": {"game": {"position": {"x": 1.0, "y": 2.0}}},
                 "stateDelta": {"game": {"weaponKills": {"operator": 1}}}}
        target = {"id": victim, "state": {"game": {"position": {"x": 3.0, "y": 4.0}}}}
        self.send(t, "player-!killed-player" if undo else "player-killed-player", actor, target)

    def cast(self, t, undo=False):
        actor = {"id": "A0", "state": {"game": {"position": {"x": 5.0, "y": 6.0}}}}
        self.send(t, "player-!used-ability" if undo else "player-used-ability", actor, {"id": "updraft"})

    def move(self, t, who, x):
        state = {"games": [{"id": "g1", "teams": [{"players": [{"id": who, "position": {"x": x, "y": 0.0}}]}]}]}
        self.send(t, "game-set-gameClock", state=state)

    def win(self, t, team="A"):
        self.send(t, "team-won-round", {"id": team, "state": {"round": {"winType": "opponentEliminated"}}})


@pytest.fixture
def feed():
    f = Feed()
    f.send(0, "series-started-game", target={"id": "g1"})
    f.round(1, 1)
    f.live(30)
    return f


def test_times_are_measured_from_barrier_drop(feed):
    feed.kill(42)
    feed.win(50)
    r = feed.replay.rounds[("g1", 1)]
    rows = round_rows(r, {})
    assert usable(r)
    assert rows["kills"][0]["t"] == pytest.approx(12)
    assert rows["kills"][0]["weapon"] == "operator"
    assert rows["rounds"][0]["length"] == pytest.approx(20)
    assert (rows["rounds"][0]["attack"], rows["rounds"][0]["defense"]) == ("A", "B")


def test_rolled_back_round_keeps_only_the_replay(feed):
    feed.kill(40)
    feed.round(1, 45, undo=True)
    feed.round(1, 60)
    feed.live(90)
    feed.kill(95, "B1", "A1")
    feed.win(99, "B")
    kills = feed.replay.rounds[("g1", 1)].kills
    assert [k["killer"] for k in kills] == ["B1"]


def test_undoing_a_later_round_returns_to_the_previous_one(feed):
    feed.win(50)
    feed.round(2, 57)
    feed.round(2, 58, undo=True)
    assert set(feed.replay.rounds) == {("g1", 1)}
    assert feed.replay.round.number == 1


def test_rolled_back_game_disappears(feed):
    feed.win(50)
    feed.send(60, "series-!started-game", target={"id": "g1"})
    assert not feed.replay.rounds and not feed.replay.games


def test_single_kill_and_cast_can_be_undone(feed):
    feed.kill(40)
    feed.kill(40, undo=True)
    feed.cast(41)
    feed.cast(42)
    feed.cast(42, undo=True)
    r = feed.replay.round
    assert r.kills == [] and "B0" not in r.dead
    assert len(r.casts) == 1


def test_positions_skip_repeats_dead_players_and_finished_rounds(feed):
    start = len(feed.replay.round.positions)
    feed.move(31, "B0", 10.0)
    feed.move(32, "B0", 10.0)
    feed.kill(33)
    feed.move(34, "B0", 20.0)
    feed.win(35)
    feed.move(36, "B1", 30.0)
    assert start == 10
    assert len(feed.replay.round.positions) == 11


def seen_at(feed, x):
    r = feed.replay.round
    return [round(p["at"] - r.live) for p in r.positions if p["player"] == "B0" and p["x"] == x]


@pytest.mark.parametrize(("target", "x"), [({"id": "B0"}, 3), ({"id": "B0", "state": {"game": {"position": {"x": 9, "y": 0}}}}, 9)])
def test_revived_player_is_recorded_when_revived(feed, target, x):
    feed.move(32, "B0", 7)
    feed.kill(33)
    feed.send(35, "player-revived-player", {"id": "B1"}, target)
    assert seen_at(feed, x)[-1] == 5


def test_a_revive_without_a_position_survives_an_undo(feed):
    feed.move(32, "B0", 7)
    feed.kill(33)
    feed.send(35, "player-revived-player", {"id": "B1"}, {"id": "B0"})
    feed.send(36, "player-!revived-player", {"id": "B1"}, {"id": "B0"})
    assert (seen_at(feed, 3), feed.replay.round.revives) == ([], [])
    feed.send(37, "player-revived-player", {"id": "B1"}, {"id": "B0"})
    assert seen_at(feed, 3) == [7]
    feed.win(40)
    revives = round_rows(feed.replay.round, {})["revives"]
    assert [(r["player"], round(r["t"])) for r in revives] == [("B0", 7)]


def test_undone_revive_and_kill_leave_no_stale_position(feed):
    feed.move(32, "B0", 7)
    feed.kill(33)
    feed.send(35, "player-revived-player", {"id": "B1"}, {"id": "B0"})
    feed.move(36, "B0", 8)
    feed.send(37, "player-!revived-player", {"id": "B1"}, {"id": "B0"})
    assert (seen_at(feed, 7), seen_at(feed, 8)) == ([2], [])
    feed.kill(38, undo=True)
    feed.move(39, "B0", 8)
    assert seen_at(feed, 8) == [9]


def test_round_without_a_winner_is_not_usable(feed):
    assert not usable(feed.replay.round)
    assert problem(feed.replay.round) == "no winner"


def test_inactive_substitutes_do_not_cost_us_the_round(feed):
    state = full_state()
    state["games"][0]["teams"][0]["players"].append(player("A5", "A") | {"participationStatus": "inactive"})
    feed.round(2, 57)
    feed.send(80, "round-ended-freezetime", state=state, full=True)
    feed.move(85, "A5", 50.0)
    feed.win(90)
    r = feed.replay.round
    assert usable(r)
    assert "A5" not in {p["player"] for p in r.players}
    assert "A5" not in {p["player"] for p in r.positions}


def test_undoing_an_item_event_removes_that_item(feed):
    for t, item in ((40, "spike"), (41, "operator")):
        feed.send(t, "player-dropped-item", {"id": "A0"}, {"id": item})
    feed.send(42, "player-!dropped-item", {"id": "A0"}, {"id": "spike"})
    assert [i["item"] for i in feed.replay.round.items] == ["operator"]


def test_undoing_barrier_drop_discards_what_followed_it(feed):
    feed.round(2, 57)
    feed.cast(60)
    feed.live(80)
    feed.kill(85)
    feed.cast(86)
    feed.send(90, "round-!ended-freezetime")
    feed.live(100)
    r = feed.replay.round
    assert r.kills == [] and r.dead == set()
    assert len(r.casts) == 1
    assert len(r.positions) == 10


def test_partial_state_at_barrier_drop_is_reported_not_guessed(feed):
    feed.round(2, 57)
    feed.send(80, "round-ended-freezetime", state={"games": [{"id": "g1"}]})
    assert problem(feed.replay.round) == "no full state at barrier drop"


def test_undoing_a_partial_barrier_drop_also_discards_events(feed):
    feed.round(2, 57)
    feed.send(80, "round-ended-freezetime", state={"games": [{"id": "g1"}]})
    feed.kill(85)
    feed.send(90, "round-!ended-freezetime")
    feed.live(100)
    assert feed.replay.round.kills == []


def test_supplement_casts_from_an_undone_period_are_left_out(feed):
    feed.round(2, 57)
    feed.live(80)
    feed.send(90, "round-!ended-freezetime")
    feed.live(100)
    feed.win(130)
    frame = {"position": {"x": 1.0, "y": 2.0}, "view": {"x": 0.0, "y": 1.0}}

    def cast(t):
        return {"occurred_at": stamp(t), "game_id": "g1", "player_id": "A0", "ability": "trapwire",
                "quality": "ok", "interpolated": frame}

    kept = list(extra_casts([cast(70), cast(85), cast(95), cast(110)], [feed.replay.round]))
    assert [round(c["t"]) for c in kept] == [-30, -5, 10]
    blind = cast(112) | {"quality": "missing", "interpolated": None}
    kept = list(extra_casts([blind], [feed.replay.round]))
    assert [(round(c["t"]), c["x"], c["vy"]) for c in kept] == [(12, None, None)]


def test_latest_validity_wins_even_in_a_partial_state(feed):
    feed.send(60, "grid-validated-series", state={"valid": True}, full=True)
    feed.send(70, "grid-invalidated-series", state={"valid": False})
    feed.send(80, "game-set-gameClock", state={"games": []})
    assert feed.replay.valid is False


def test_marker_goes_stale_when_an_input_changes(tmp_path):
    source = tmp_path / "feed.zst"
    source.write_bytes(b"one")
    before = fingerprint("s", source, None)
    assert fingerprint("s", source, None) == before
    assert fingerprint("S", source, None) != before
    made = source.stat()
    source.write_bytes(b"two")
    os.utime(source, ns=(made.st_atime_ns, made.st_mtime_ns))
    assert fingerprint("s", source, None) != before


def test_primary_weapon_prefers_the_rifle_slot():
    assert primary_weapon(["Melee", "Classic", "Operator", "heavyShield"]) == "Operator"
    assert primary_weapon(["Melee", "Ghost"]) == "Ghost"
    assert primary_weapon(["Melee"]) is None


def test_each_feed_session_gets_its_own_replay():
    def envelope(kind, game="g1"):
        event = {"id": "e", "type": kind, "target": {"id": game}, "seriesState": None}
        return {"occurredAt": stamp(0), "events": [event]}

    feed = [envelope("grid-started-feed"), envelope("series-started-game"),
            envelope("grid-started-feed"), envelope("series-started-game", "g2")]
    assert [r.game for r in replays(feed)] == ["g1", "g2"]


def test_a_series_is_extracted_again_when_one_of_its_files_is_gone(tmp_path, monkeypatch):
    runs = []
    monkeypatch.setattr(extract, "extract_series", lambda *_: runs.append(1) or {"kills": [{"t": 1}], "revives": []})
    (tmp_path / "kills").mkdir()
    (tmp_path / "feed").touch()

    def extract_one(name):
        inputs = extract.prepare_one(name, tmp_path / "feed", None, tmp_path, tmp_path / "staging")
        if inputs:
            extract.publish(name, inputs, tmp_path, tmp_path / "staging")

    extract_one("s")
    extract_one("s")
    assert len(runs) == 1
    (tmp_path / "kills" / "s.parquet").unlink()
    extract_one("s")
    assert len(runs) == 2
    assert extract.finished(tmp_path, "s") == fingerprint("s", tmp_path / "feed", None)
    extract_one("S")
    assert len(runs) == 3
    assert {"S.done", "S.parquet"} <= {path.name for path in tmp_path.rglob("*")}
    assert extract.finished(tmp_path, "S") == fingerprint("S", tmp_path / "feed", None)
