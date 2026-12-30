import hashlib
import itertools
import math
import shutil
from datetime import UTC, datetime, timedelta

import duckdb
import numpy as np
import pandas as pd

from tells.backtest import SHARE
from tells.config import CACHE_DIR, DATA_DIR, ROOT
from tells.extract import finish
from tells.lock import alone
from tells.sites import SITES
from tells.store import DB_PATH, build

MAPS = ("lotus", "ascent", "haven")
LEAGUES = {
    "VCT": ("Made-up League", "Northgate", "Paper Lanterns", "Kettle Black", "Low Tide", "Red Ledger",
            "Quiet Hours", "Copper Line", "Night Bus", "Glass Orchard", "Second Breakfast"),
    "Game Changers": ("Game Changers Made-up League", "Ferrywork", "Tin Comets", "Open Window", "Marble Run", "Long Division",
                      "Soft Reset", "Postcard", "Eleven Moons", "Blue Kettle", "Slow Train"),
}
ROLES = (("Omen",), ("Cypher", "Killjoy"), ("Sova",), ("Jett",), ("Breach",))
KIT = {
    "Omen": {"paranoia": 1}, "Cypher": {"trapwire": 2, "spycam": 1}, "Killjoy": {"alarmbot": 1, "nanoswarm": 2},
    "Sova": {"recon-bolt": 2, "owl-drone": 1}, "Jett": {}, "Breach": {"flashpoint": 2, "aftershock": 1},
}
SINGLE = {"paranoia", "owl-drone", "aftershock"}
# Flash spots are dealt again when the test period starts, so a fair check must fail them
FADING = {"flashpoint", "paranoia"}
# How often the three popular spots are used, and how alike players are
POPULAR = (0.45, 0.2, 0.1)
SPREAD = 20
ROUNDS = 20
STEP = 2.0
SEASON = datetime(2026, 1, 10, 15, tzinfo=UTC)
TABLES = ("games", "rounds", "players", "positions", "kills", "casts")
BUILT = ("matches", "round_info", "player_rounds", "casts", "positions", "kills", "charges", "teams", "build_info")


def floor_plan(name):
    """Invents a floor plan around a map's site centres: two spawns, one hub and one lane per site."""
    sites = {letter: np.array(at, float) for letter, at in SITES[name].items()}
    centre = np.mean(list(sites.values()), axis=0)
    ends = list(sites.values())
    along = (ends[-1] - ends[0]) / np.linalg.norm(ends[-1] - ends[0])
    away = np.array([-along[1], along[0]])
    hub = centre + away * 6500
    lanes = {letter: hub + (at - hub) * 0.5 + (at - centre) * 0.45 for letter, at in sites.items()}
    return {"sites": sites, "hub": hub, "lanes": lanes, "attack": centre + away * 10500, "defend": centre - away * 5500}


def cell_centre(point):
    return np.floor(point / 1000) * 1000 + 500


def spots(plan, side):
    """Lists the squares utility can be cast from on one side."""
    if side == "defender":
        around = ((-1000, 0), (1000, 0), (0, 1000), (0, -1000))
        return [cell_centre(at + np.array(move)) for at in plan["sites"].values() for move in around]
    return [cell_centre(plan["lanes"][s] + (at - plan["lanes"][s]) * part) for s, at in plan["sites"].items() for part in (0.1, 0.4, 0.7)]


class Season:
    """Plays made-up matches between made-up teams whose habits are known in advance."""

    def __init__(self, seed=7, meetings=2):
        self.rng = np.random.default_rng(seed)
        self.rows = {name: [] for name in TABLES}
        self.meta, self.series, self.teams, self.meetings = [], [], {}, meetings
        self.plans = {name: floor_plan(name) for name in MAPS}
        self.spots = {(name, side): spots(plan, side) for name, plan in self.plans.items() for side in ("attacker", "defender")}
        self.favourites = {}
        for league, (event, *names) in LEAGUES.items():
            self.found_teams(league, names)
            self.play_league(league, event, names)

    def found_teams(self, league, names):
        rng = self.rng
        untraded, careless = (rng.permutation(np.linspace(low, high, len(names))) for low, high in ((0.45, 0.9), (0.2, 0.7)))
        for i, name in enumerate(names):
            taste = {m: rng.dirichlet(np.full(len(SITES[m]), 4.0)) for m in MAPS}
            agents = [role[i % len(role)] for role in ROLES]
            self.teams[name] = {"id": f"demo-{league[0].lower()}{i + 1}", "agents": agents, "taste": taste, "untraded": untraded[i],
                                "careless": careless[i], "eager": rng.uniform(0.1, 0.9), "operator": rng.uniform(0.3, 0.7)}

    def taste_for(self, player, league, name, side, ability, late):
        """Returns how often a player uses each spot: popular spots are shared, and each player leans on them differently."""
        when = late if ability in FADING else False
        shared, own = (league, name, side, ability, when), (player, name, side, ability, when)
        if shared not in self.favourites:
            rates = np.full(len(self.spots[name, side]), 0.02)
            rates[:3] = POPULAR
            self.favourites[shared] = self.rng.permutation(rates)
        if own not in self.favourites:
            usual = self.favourites[shared]
            drawn = self.rng.beta(usual * SPREAD, (1 - usual) * SPREAD)
            self.favourites[own] = drawn * min(1, 0.98 / drawn.sum())
        return self.favourites[own]

    def play_league(self, league, event, names):
        pairs = [pair for _ in range(self.meetings) for pair in itertools.combinations(names, 2)]
        self.rng.shuffle(pairs)
        turn = (math.ceil(SHARE * 2 * len(pairs)) - 1) // 2
        for n, pair in enumerate(pairs):
            series = f"demo-{league[0].lower()}-{n + 1}"
            self.series.append({"series_id": series, "event": event, "file": f"val/{series}.made-up", "ability_supplement": ""})
            for game, name in enumerate(self.rng.permutation(MAPS)[:2], 1):
                began = SEASON + timedelta(days=n, hours=2 * game)
                self.meta.append({"title": "val", "series_id": series, "game_id": str(game), "session": 1,
                                  "started_at": began.isoformat(), "session_valid": "true"})
                self.play_map({"series": series, "session": 1, "game": str(game)}, league, name, pair, late=n >= turn)

    def play_map(self, key, league, name, pair, late):
        plan = self.plans[name]
        corners = np.array([*plan["sites"].values(), plan["attack"], plan["defend"]])
        (low_x, low_y), (high_x, high_y) = corners.min(axis=0) - 2500, corners.max(axis=0) + 2500
        self.rows["games"].append(key | {"valid": True, "map": name, "patch": "demo", "min_x": low_x, "min_y": low_y,
                                         "max_x": high_x, "max_y": high_y})
        for number in range(1, ROUNDS + 1):
            attack, defense = pair if number <= ROUNDS // 2 else pair[::-1]
            self.play_round(key | {"round": number}, league, name, attack, defense, late)

    def play_round(self, key, league, name, attack, defense, late):
        rng, plan = self.rng, self.plans[name]
        letters = list(plan["sites"])
        site = str(rng.choice(letters, p=self.teams[attack]["taste"][name]))
        lean = site if rng.random() < 0.8 else str(rng.choice(letters))
        length = rng.uniform(60, 95)
        people = [(team, i) for team in (attack, defense) for i in range(5)]
        died = self.fight(key, attack, defense, people, length)
        smoke_at = rng.uniform(6, 9)
        # A Game Changers smoke says nothing about the site here, so a fair check must not pass it
        smoke_site = site if league == "VCT" and rng.random() < 0.9 else str(rng.choice(letters))
        planted = rng.random() < 0.65
        plant = plan["sites"][site] + rng.uniform(-600, 600, 2)
        self.rows["rounds"].append(key | {
            "attack": self.teams[attack]["id"], "defense": self.teams[defense]["id"],
            "winner": self.teams[attack if rng.random() < (0.62 if planted else 0.3) else defense]["id"], "win_type": "made up",
            "length": length, "plant_t": rng.uniform(22, 45) if planted else None,
            "plant_x": plant[0] if planted else None, "plant_y": plant[1] if planted else None})
        for team, i in people:
            side = "attacker" if team == attack else "defender"
            self.play_person(key, league, name, team, i, side, died.get((team, i), length), late,
                             self.route(plan, team, i, side, site, lean, (smoke_at, smoke_site)))
            if side == "attacker" and i == 0 and died.get((team, i), length) > smoke_at:
                at = cell_centre(plan["lanes"][smoke_site]) + rng.normal(0, 100, 2)
                self.cast(key, team, i, "dark-cover", smoke_at, at)

    def route(self, plan, team, i, side, site, lean, smoke):
        """Plans where one player is at a few moments. Positions in between are filled in."""
        rng, sites = self.rng, plan["sites"]
        if side == "attacker":
            if i == 0:
                stand = cell_centre(plan["lanes"][smoke[1]])
                return [(0, plan["attack"]), (smoke[0] - 3, stand), (smoke[0] + 2, stand), (24, sites[site]), (99, sites[site])]
            inside = plan["lanes"][lean] + (sites[lean] - plan["lanes"][lean]) * 0.35
            return [(0, plan["attack"]), (4, plan["hub"]), (10, inside), (15, inside), (24, sites[site]), (99, sites[site])]
        letters = list(sites)
        home = letters[i % len(letters)]
        ahead = i == 3 and rng.random() < self.teams[team]["eager"]
        early = plan["lanes"][home] if ahead else sites[home]
        return [(0, sites[home]), (4, early), (18, early), (26, sites[home]), (38, sites[site]), (99, sites[site])]

    def play_person(self, key, league, name, team, i, side, until, late, route):
        rng, made = self.rng, self.teams[team]
        agent, player = made["agents"][i], f"{made['id']}-{i + 1}"
        times, stops = np.array([t for t, _ in route]), np.array([at for _, at in route])
        t = np.arange(rng.uniform(0, 0.5), min(until, 60), STEP)
        settle = np.where(t < 4, 500, 1500 if side == "defender" else 900) if i else np.full(len(t), 120)
        x, y = (np.interp(t, times, stops[:, axis]) + rng.uniform(-1, 1, len(t)) * settle for axis in (0, 1))
        self.rows["positions"].append((key | {"player": player}, t, x, y))
        weapon = "Operator" if i == 3 and rng.random() < made["operator"] * (1 if side == "defender" else 0.5) else "Vandal"
        kit = KIT[agent] | ({"dark-cover": 2} if agent == "Omen" else {})
        self.rows["players"].append(key | {
            "player": player, "name": f"{team} {i + 1}", "team": made["id"], "side": side, "agent": f"demo-{agent}", "weapon": weapon,
            "armor": 50, "loadout": 3900, "x": x[0], "y": y[0], "charges": str(kit)})
        for ability in KIT[agent]:
            rates = self.taste_for(player, league, name, side, ability, late)
            if ability in SINGLE and rng.random() < made["careless"]:
                continue
            spot = int(rng.choice(len(rates) + 1, p=[*rates, 1 - rates.sum()]))
            when = rng.uniform(2, 14 if ability not in SINGLE else 25)
            if spot < len(rates) and when < until:
                self.cast(key, team, i, ability, when, self.spots[name, side][spot] + rng.normal(0, 130, 2))

    def cast(self, key, team, i, ability, when, at):
        view = self.rng.normal(0, 1, 2)
        view /= np.linalg.norm(view)
        self.rows["casts"].append(key | {"player": f"{self.teams[team]['id']}-{i + 1}", "ability": ability, "t": when,
                                         "x": at[0], "y": at[1], "vx": view[0], "vy": view[1], "in_feed": True})

    def fight(self, key, attack, defense, people, length):
        """Kills players one by one. How often a death is traded depends on the team, how early it comes doesn't."""
        rng, died, t = self.rng, {}, 8 + self.rng.exponential(14)
        while t < length - 6 and len(died) < 8:
            alive = [p for p in people if p not in died]
            victim = alive[rng.integers(len(alive))]
            rivals = [p for p in alive if p[0] != victim[0]]
            if not rivals:
                break
            killer = rivals[rng.integers(len(rivals))]
            died[victim] = t
            self.kill(key, killer, victim, t)
            friends = [p for p in alive if p[0] == victim[0] and p != victim]
            if friends and rng.random() > self.teams[victim[0]]["untraded"]:
                t += rng.uniform(0.5, 4)
                died[killer] = t
                self.kill(key, friends[rng.integers(len(friends))], killer, t)
            t += 5.5 + rng.exponential(7)
        return died

    def kill(self, key, killer, victim, t):
        names = {part: f"{self.teams[who[0]]['id']}-{who[1] + 1}" for part, who in (("killer", killer), ("victim", victim))}
        self.rows["kills"].append(key | {"valid": True, "t": t, "kind": "kill", **names, "weapon": "Vandal"})

    def frames(self):
        out = {name: joined(rows) if name == "positions" else pd.DataFrame(rows) for name, rows in self.rows.items()}
        for name in ("rounds", "players", "positions", "casts"):
            out[name]["valid"] = True
        out["kills"] = placed(out["kills"], out["positions"])
        return out


def joined(paths):
    """Turns each player's path into rows, without making a table per player."""
    who, *spots = zip(*paths, strict=True)
    keys = pd.DataFrame(who)
    out = keys.loc[np.repeat(keys.index, [len(t) for t in spots[0]])].reset_index(drop=True)
    return out.assign(**{name: np.concatenate(part) for name, part in zip("txy", spots, strict=True)})


def placed(kills, positions):
    """Adds where each player in a kill was last seen."""
    key = ["series", "session", "game", "round", "player"]
    seen = positions[[*key, "t", "x", "y"]].sort_values("t")
    out = kills.sort_values("t")
    for who, letter in (("killer", "k"), ("victim", "v")):
        found = seen.rename(columns={"player": who, "x": f"{letter}x", "y": f"{letter}y"})
        out = pd.merge_asof(out, found, on="t", by=[*key[:4], who])
    return out


def write(season, folder):
    """Writes a made-up season in the same files the real pipeline reads."""
    tables, data = folder / "tables", folder / "data"
    for old in (tables, data):
        shutil.rmtree(old, ignore_errors=True)
    for name, frame in season.frames().items():
        (tables / name).mkdir(parents=True)
        frame.to_parquet(tables / name / "demo.parquet", index=False)
    finish(tables, "demo", "made up")
    (data / "meta").mkdir(parents=True)
    (data / "val").mkdir()
    pd.DataFrame(season.meta).to_csv(data / "meta" / "games.csv", index=False)
    teams = [{"title": "val", "team_id": made["id"], "name": name} for name, made in season.teams.items()]
    pd.DataFrame(teams).to_csv(data / "meta" / "teams.csv", index=False)
    agents = [{"title": "val", "character_id": f"demo-{agent}", "name": agent} for agent in KIT]
    pd.DataFrame(agents).to_csv(data / "meta" / "characters.csv", index=False)
    pd.DataFrame(season.series).to_csv(data / "val" / "series.csv", index=False)
    return tables, data


def made_by():
    """Names the code a demo was made with, so an older one is replaced."""
    digest = hashlib.sha256()
    for name in ("demo.py", "store.py", "abilities.py", "sites.py"):
        digest.update((ROOT / "tells" / name).read_bytes())
    return digest.hexdigest()


def make(folder, season=None):
    """Builds a database from made-up matches and marks it, so every screen can say so."""
    folder.mkdir(parents=True, exist_ok=True)
    tables, data = write(season or Season(), folder)
    fresh = folder / "tells.new"
    fresh.unlink(missing_ok=True)
    with duckdb.connect(str(fresh)) as con:
        build(con, tables, data)
        con.execute("create table made_up as select ? as code", [made_by()])
    fresh.replace(folder / "tells.duckdb")


def is_made_up(con):
    return bool(con.execute("select count(*) from duckdb_tables() where table_name = 'made_up'").fetchall()[0][0])


def up_to_date(path):
    """Tells whether a finished demo from this code is there. A damaged one counts as missing."""
    if not path.exists():
        return False
    try:
        with duckdb.connect(str(path), read_only=True) as con:
            filled = all(con.execute(f"select 1 from {name} limit 1").fetchall() for name in BUILT)
            con.execute("select 1 from revives limit 1")
            return filled and con.execute("select code from made_up").fetchall() == [(made_by(),)]
    except duckdb.Error:
        return False


def main():
    if DATA_DIR != CACHE_DIR / "data":
        raise SystemExit("Run python -m tells demo, which keeps made-up matches apart from real ones.")
    if not up_to_date(DB_PATH):
        with alone("demo", CACHE_DIR):
            if not up_to_date(DB_PATH):
                make(CACHE_DIR)


if __name__ == "__main__":
    main()
