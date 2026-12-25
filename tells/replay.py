from dataclasses import dataclass, field
from typing import ClassVar

from tells.feed import seconds, starts_session

SIDEARMS = {"Classic", "Shorty", "Frenzy", "Ghost", "Sheriff", "Bandit"}
NOT_WEAPONS = {"Melee", "Spike", "heavyShield", "lightShield", "regenShield"}
KILL_KINDS = {
    "player-killed-player": "kill",
    "player-teamkilled-player": "teamkill",
    "player-selfkilled-player": "self",
}


@dataclass
class Round:
    game: str
    number: int
    started: float
    live: float | None = None
    barrier: float | None = None
    undone: list = field(default_factory=list)
    ended: float | None = None
    winner: str | None = None
    win_type: str | None = None
    plant: dict | None = None
    players: list = field(default_factory=list)
    positions: list = field(default_factory=list)
    kills: list = field(default_factory=list)
    revives: list = field(default_factory=list)
    casts: list = field(default_factory=list)
    items: list = field(default_factory=list)
    dead: set = field(default_factory=set)
    last_xy: dict = field(default_factory=dict)


def weapon_of(actor):
    delta = (actor.get("stateDelta") or {}).get("game") or {}
    return next(iter(delta.get("weaponKills") or {}), None)


def primary_weapon(names):
    guns = [n for n in names if n not in NOT_WEAPONS]
    return next((g for g in guns if g not in SIDEARMS), guns[0] if guns else None)


def xy(player):
    position = (player or {}).get("position") or {}
    return position.get("x"), position.get("y")


def replays(envelopes):
    replay = None
    for envelope in envelopes:
        if replay is None or starts_session(envelope):
            if replay:
                yield replay
            replay = Replay()
        replay.feed(envelope)
    if replay:
        yield replay


def drop_last(rows, **match):
    for i in range(len(rows) - 1, -1, -1):
        if all(rows[i][k] == v for k, v in match.items()):
            del rows[i]
            return True
    return False


class Replay:
    """Turns one feed session into rounds, undoing every rolled-back event."""

    def __init__(self):
        self.games = {}
        self.rounds = {}
        self.game = None
        self.round = None
        self.final_state = None
        self.valid = None

    def feed(self, envelope):
        now = seconds(envelope["occurredAt"])
        for event in envelope["events"]:
            state = event.get("seriesState") or {}
            if event.get("includesFullState") and state:
                self.final_state = state
            self.valid = state.get("valid", self.valid)
            handler = self.HANDLERS.get(event["type"])
            if handler:
                handler(self, event, now)
            self._track_positions(state, now)

    def _current(self, state):
        return next((g for g in state.get("games") or [] if g["id"] == self.game), None)

    def _start_game(self, event, now):
        self.game = event["target"]["id"]
        self.round = None

    def _undo_game(self, event, now):
        gone = event["target"]["id"]
        self.games.pop(gone, None)
        self.rounds = {k: r for k, r in self.rounds.items() if k[0] != gone}
        if self.game == gone:
            self.game = self.round = None

    def _start_round(self, event, now):
        self.game = event["actor"]["id"]
        number = event["target"]["state"]["sequenceNumber"]
        self.round = Round(self.game, number, now)
        self.rounds[(self.game, number)] = self.round

    def _undo_round(self, event, now):
        game, number = event["actor"]["id"], event["target"]["state"]["sequenceNumber"]
        self.rounds = {k: r for k, r in self.rounds.items() if k[0] != game or k[1] < number}
        self.round = self.rounds.get((game, number - 1))

    def _go_live(self, event, now):
        if self.round:
            self.round.barrier = now
        game = self._current(event.get("seriesState") or {})
        if not self.round or not game or not event.get("includesFullState"):
            return
        r = self.round
        r.live, r.players = now, []
        self.games[self.game] = {
            "map": game["map"]["name"],
            "patch": (game.get("titleVersion") or {}).get("name"),
            "bounds": game["map"].get("bounds"),
        }
        for team in game["teams"]:
            for player in team["players"]:
                if player.get("participationStatus") != "inactive":
                    r.players.append(self._loadout(team, player))

    @staticmethod
    def _loadout(team, player):
        names = [i["name"] for i in (player.get("inventory") or {}).get("items", [])]
        x, y = xy(player)
        return {
            "player": player["id"],
            "name": player["name"],
            "team": team["id"],
            "side": team["side"],
            "agent": (player.get("character") or {}).get("id"),
            "weapon": primary_weapon(names),
            "armor": player.get("currentArmor"),
            "loadout": player.get("loadoutValue"),
            "money": player.get("money"),
            "charges": {a["id"]: a.get("charges") for a in player.get("abilities") or []},
            "x": x,
            "y": y,
        }

    def _undo_live(self, event, now):
        r = self.round
        if not r or r.barrier is None:
            return
        for name in ("kills", "revives", "casts", "items"):
            setattr(r, name, [row for row in getattr(r, name) if row["at"] < r.barrier])
        r.undone.append((r.barrier, now))
        r.positions, r.players, r.dead, r.last_xy = [], [], set(), {}
        r.live = r.barrier = r.plant = r.ended = r.winner = r.win_type = None

    def _win_round(self, event, now):
        if self.round:
            self.round.ended = now
            self.round.winner = event["actor"]["id"]
            self.round.win_type = event["actor"]["state"]["round"].get("winType")

    def _undo_win(self, event, now):
        if self.round:
            self.round.ended = self.round.winner = self.round.win_type = None

    def _kill(self, event, now):
        if not self.round:
            return
        actor, target = event["actor"], event["target"]
        kx, ky = xy(actor["state"].get("game"))
        vx, vy = xy(target["state"].get("game"))
        self.round.kills.append({
            "at": now, "kind": KILL_KINDS[event["type"]], "killer": actor["id"], "victim": target["id"],
            "weapon": weapon_of(actor), "kx": kx, "ky": ky, "vx": vx, "vy": vy,
        })
        self.round.dead.add(target["id"])

    def _undo_kill(self, event, now):
        if self.round:
            victim = event["target"]["id"]
            drop_last(self.round.kills, killer=event["actor"]["id"], victim=victim)
            self.round.dead.discard(victim)

    def _revive(self, event, now):
        if self.round:
            who = event["target"]["id"]
            self.round.dead.discard(who)
            self.round.revives.append({"at": now, "player": who})
            spot = xy((event["target"].get("state") or {}).get("game"))
            if spot[0] is None:
                spot = self._last_spot(who)
            if spot[0] is not None and self.round.live is not None:
                self.round.last_xy[who] = spot
                self.round.positions.append({"at": now, "player": who, "x": spot[0], "y": spot[1]})

    def _last_spot(self, who):
        died = next(((k["vx"], k["vy"]) for k in reversed(self.round.kills) if k["victim"] == who), (None, None))
        seen = ((p["x"], p["y"]) for p in reversed(self.round.positions) if p["player"] == who)
        return died if died[0] is not None else next(seen, died)

    def _undo_revive(self, event, now):
        if self.round:
            who = event["target"]["id"]
            drop_last(self.round.revives, player=who)
            self.round.dead.add(who)
            self.round.last_xy.pop(who, None)
            died = max((k["at"] for k in self.round.kills if k["victim"] == who), default=now)
            self.round.positions = [p for p in self.round.positions if p["player"] != who or p["at"] <= died]

    def _cast(self, event, now):
        if self.round:
            x, y = xy(event["actor"]["state"].get("game"))
            self.round.casts.append({
                "at": now, "event": event["id"], "player": event["actor"]["id"],
                "ability": event["target"]["id"], "x": x, "y": y,
            })

    def _undo_cast(self, event, now):
        if self.round:
            drop_last(self.round.casts, player=event["actor"]["id"], ability=event["target"]["id"])

    def _plant(self, event, now):
        if self.round:
            x, y = xy(event["actor"]["state"].get("game"))
            player = event["actor"]["id"] if event["actor"]["type"] == "player" else None
            self.round.plant = {"at": now, "player": player, "x": x, "y": y}

    def _undo_plant(self, event, now):
        if self.round:
            self.round.plant = None

    def _item(self, event, now):
        if self.round:
            action = "pickup" if event["type"].endswith("pickedUp-item") else "drop"
            self.round.items.append({
                "at": now, "player": event["actor"]["id"], "item": event["target"]["id"], "action": action,
            })

    def _undo_item(self, event, now):
        if self.round:
            action = "pickup" if event["type"].endswith("pickedUp-item") else "drop"
            drop_last(self.round.items, player=event["actor"]["id"], item=event["target"]["id"], action=action)

    def _track_positions(self, state, now):
        r = self.round
        if not r or r.live is None or r.ended is not None:
            return
        active = {p["player"] for p in r.players}
        for team in (self._current(state) or {}).get("teams") or []:
            for player in team.get("players") or []:
                spot = xy(player)
                who = player["id"]
                if spot[0] is None or who not in active or who in r.dead or r.last_xy.get(who) == spot:
                    continue
                r.last_xy[who] = spot
                r.positions.append({"at": now, "player": who, "x": spot[0], "y": spot[1]})

    HANDLERS: ClassVar[dict] = {
        "series-started-game": _start_game,
        "series-!started-game": _undo_game,
        "game-started-round": _start_round,
        "game-!started-round": _undo_round,
        "round-ended-freezetime": _go_live,
        "round-!ended-freezetime": _undo_live,
        "team-won-round": _win_round,
        "team-!won-round": _undo_win,
        "player-killed-player": _kill,
        "player-teamkilled-player": _kill,
        "player-selfkilled-player": _kill,
        "player-!killed-player": _undo_kill,
        "player-!teamkilled-player": _undo_kill,
        "player-!selfkilled-player": _undo_kill,
        "player-revived-player": _revive,
        "player-selfrevived-player": _revive,
        "player-!revived-player": _undo_revive,
        "player-!selfrevived-player": _undo_revive,
        "player-used-ability": _cast,
        "player-!used-ability": _undo_cast,
        "player-completed-plantBomb": _plant,
        "team-completed-plantBomb": _plant,
        "player-!completed-plantBomb": _undo_plant,
        "team-!completed-plantBomb": _undo_plant,
        "player-pickedUp-item": _item,
        "player-dropped-item": _item,
        "player-!pickedUp-item": _undo_item,
        "player-!dropped-item": _undo_item,
    }
