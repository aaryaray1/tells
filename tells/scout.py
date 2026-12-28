from dataclasses import dataclass, field

from tells.abilities import KINDS, describe
from tells.habits import PRIOR_ROUNDS, Habit
from tells.store import LEAGUE

CELL = 1000
PHASES = ((0, 20), (20, 40), (40, 140))
SNIPERS = ("Operator", "Outlaw", "Marshal")
WEAPONS = (*SNIPERS, "Odin")
FORWARD_SHARE = 0.35
MIN_MAP_ROUNDS = 200
MIN_PEER_ROUNDS = 30
MAX_FINDINGS = 40
MIN_EXPECTED = 0.2
MOST_HABITS = 3
ROUND_KEY = "series, session, game, round"
COLUMNS = ("team", "map", "side", "player", "agent", "patch", "composition")


@dataclass(frozen=True)
class Filters:
    team: str
    map: str | None = None
    side: str | None = None
    player: str | None = None
    agent: str | None = None
    patch: str | None = None
    composition: str | None = None

    def where(self, skip=()):
        used = {c: getattr(self, c) for c in COLUMNS if c not in skip and getattr(self, c) is not None}
        return " and ".join(f"{c} = ${c}" for c in used), used


@dataclass
class Finding:
    player: str
    name: str
    agent: str
    side: str
    league: str
    ability: str
    x: float
    y: float
    aim: tuple | None
    time: float
    cell: tuple
    habit: Habit
    kind: str = field(default="other")
    peers: dict = field(default_factory=dict)
    compared: bool = True

    def as_dict(self):
        low, high = self.habit.interval
        return {
            "player": self.player, "name": self.name, "agent": self.agent, "side": self.side, "league": self.league,
            "ability": self.ability, "abilityName": describe(self.ability).name, "kind": self.kind,
            "x": round(self.x), "y": round(self.y), "aim": self.aim, "time": round(self.time, 1),
            "cell": self.cell, "hits": self.habit.hits, "rounds": self.habit.rounds,
            "maps": self.habit.matches, "rate": self.habit.rate, "low": low, "high": high,
            "others": self.habit.league_rate if self.compared else None, "peers": self.peers,
            "expected": self.habit.expected if self.compared else None,
            "edge": self.habit.edge if self.compared else None,
        }


def rows(con, query, params):
    cursor = con.execute(query, params)
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def options(con):
    teams = rows(con, """
        select p.team as id, t.name, count(distinct (p.series, p.session, p.game, p.round)) as rounds,
               list(distinct p.map order by p.map) as maps, max(p.began)::date::varchar as latest
        from player_rounds p join teams t using (team) group by all order by t.name""", {})
    maps = rows(con, "select map, count(*) as rounds from round_info group by all having count(*) >= $least"
                     " order by map", {"least": MIN_MAP_ROUNDS})
    return {"teams": teams, "maps": maps, "kinds": list(KINDS), "weapons": list(WEAPONS)}


def choices(con, filters):
    """Lists what each other filter can still be set to for this team and map."""
    out = {}
    for column in ("player", "agent", "patch", "composition"):
        where, params = filters.where(skip=("player", "agent", "patch", "composition"))
        label = "any_value(name)" if column == "player" else column
        out[column] = rows(con, f"""
            select {column} as id, {label} as name, count(distinct (series, session, game, round)) as rounds
            from player_rounds where {where} and {column} is not null
            group by {column} order by rounds desc""", params)
    return out


def sample(con, filters):
    where, params = filters.where()
    return rows(con, f"""
        select count(distinct ({ROUND_KEY})) as rounds, count(distinct (series, session, game)) as maps,
               min(began)::date::varchar as first, max(began)::date::varchar as last
        from player_rounds where {where}""", params)[0]


def leagues_played(con, filters):
    where, params = filters.where()
    query = f"select distinct {LEAGUE} as league from player_rounds where {where} order by league"
    return [r["league"] for r in rows(con, query, params)]


UTILITY = """
with mine as (select *, {league} as league from player_rounds where {where}),
chances as (select player, any_value(name) as name, agent, side, league, count(*) as rounds,
                   count(distinct (series, session, game)) as maps from mine group by player, agent, side, league),
used as (select m.player, m.agent, m.side, m.league, c.ability, c.kind, floor(c.x / $cell)::int as cx,
                floor(c.y / $cell)::int as cy, avg(c.x) as x, avg(c.y) as y, avg(c.vx) as vx, avg(c.vy) as vy,
                median(c.t) as time, count(distinct ({key})) as hits
         from mine m join casts c using ({key}, player)
         where c.x is not null and c.y is not null and c.kind = any($kinds) and ($ability is null or c.ability = $ability)
         group by all),
others as (select *, {league} as league from player_rounds where map = $map and team <> $team),
peers as (select agent, side, league, count(*) as rounds, count(distinct (series, session, game)) as maps
          from others group by all),
peer_hits as (select p.agent, p.side, p.league, c.ability, floor(c.x / $cell)::int as cx, floor(c.y / $cell)::int as cy,
                     count(distinct ({key}, p.player)) as hits
              from others p join casts c using ({key}, player)
              where c.x is not null and c.y is not null and c.kind = any($kinds)
              group by all)
select u.*, c.name, c.rounds, c.maps, coalesce(h.hits, 0) as peer_hits,
       coalesce(p.rounds, 0) as peer_rounds, coalesce(p.maps, 0) as peer_maps
from used u join chances c using (player, agent, side, league)
left join peers p using (agent, side, league)
left join peer_hits h using (agent, side, league, ability, cx, cy)
where c.rounds >= $least
"""

HEAT = """
select floor(c.x / $size)::int as cx, floor(c.y / $size)::int as cy, count(distinct ({key})) as rounds
from player_rounds join casts c using ({key}, player)
where {where} and c.x is not null and c.y is not null and c.kind = any($kinds) and ($ability is null or c.ability = $ability)
group by all
"""


def ranking(edge, rounds, *identity):
    """Orders habits the same way on screen and in the backtest, with no ties left to chance."""
    return (-round(edge, 9), -rounds, *identity)


def aim_of(row):
    if row["vx"] is None or row["vy"] is None:
        return None
    length = (row["vx"] ** 2 + row["vy"] ** 2) ** 0.5
    return (round(row["vx"] / length, 2), round(row["vy"] / length, 2)) if length >= 0.6 else None


def utility(con, filters, kinds=("placeable",), ability=None, least=10, size=250, limit=MAX_FINDINGS,
            least_peers=MIN_PEER_ROUNDS, weights=None):
    """Ranks a team's habits, mixing in other players' rate by the weight each kind and league was given."""
    where, params = filters.where()
    shared = params | {"kinds": list(kinds), "ability": ability}
    found = rows(con, UTILITY.format(where=where, key=ROUND_KEY, league=LEAGUE),
                 shared | {"team": filters.team, "map": filters.map, "cell": CELL, "least": least})
    findings = [Finding(
        r["player"], r["name"], r["agent"], r["side"], r["league"], r["ability"], r["x"], r["y"], aim_of(r), r["time"],
        (r["cx"], r["cy"]), Habit(r["hits"], r["rounds"], r["maps"], r["peer_hits"] / max(r["peer_rounds"], 1),
                                    (weights or {}).get(r["kind"], {}).get(r["league"], PRIOR_ROUNDS)), r["kind"],
        {"hits": r["peer_hits"], "rounds": r["peer_rounds"], "maps": r["peer_maps"]}, r["peer_rounds"] >= least_peers,
    ) for r in found]
    findings.sort(key=lambda f: (not f.compared, *ranking(
        f.habit.edge, f.habit.rounds, f.player, f.agent, f.ability, *f.cell, f.side, f.league)))
    heat = rows(con, HEAT.format(where=where, key=ROUND_KEY), shared | {"size": size})
    return {"sample": sample(con, filters), "findings": [f.as_dict() for f in findings[:limit]],
            "uncompared": len({(f.player, f.agent, f.side, f.league) for f in findings if not f.compared}),
            "leagues": sorted({f.league for f in findings}),
            "leastPeers": least_peers, "heat": heat, "heatSize": size}


OPERATOR = """
with mine as (select * from player_rounds where {where}),
held as (select * from mine where weapon = $weapon),
territory as (
    select r.map, floor(p.x / $cell)::int as cx, floor(p.y / $cell)::int as cy,
           avg((r.side = 'attacker')::int) as attackers, count(*) as seen
    from positions p join player_rounds r using ({key}, player)
    where r.map in (select map from held) and p.t between 0 and 20 group by all),
spots as (
    select h.player, h.side, {key}, p.t, p.x, p.y,
           coalesce(z.seen >= 50 and $forward <= case h.side when 'defender' then z.attackers
                    else 1 - z.attackers end, false) as ahead
    from held h join positions p using ({key}, player)
    left join territory z on z.map = h.map and z.cx = floor(p.x / $cell)::int and z.cy = floor(p.y / $cell)::int
    where p.t between 0 and 140)
"""


def phase_case():
    parts = " ".join(f"when t < {high} then {i}" for i, (_, high) in enumerate(PHASES))
    return f"case {parts} else {len(PHASES) - 1} end"


def held_rounds(filters, weapon):
    where, params = filters.where()
    shared = params | {"weapon": weapon, "cell": CELL, "forward": FORWARD_SHARE}
    return OPERATOR.format(where=where, key=ROUND_KEY), shared


def holders(con, filters, weapon="Operator"):
    where, params = filters.where()
    return rows(con, f"""
        select player, any_value(name) as name, agent, side, count(*) as rounds, avg(won::int) as won,
               count(distinct (series, session, game)) as maps
        from player_rounds where {where} and weapon = $weapon group by player, agent, side
        order by rounds desc, player, agent, side""", params | {"weapon": weapon})


def phases(con, filters, weapon="Operator"):
    """Counts rounds each holder spent forward in each part of the round, on one map or on all of them."""
    base, shared = held_rounds(filters, weapon)
    return rows(con, base + f"""
        , each as (select player, side, {ROUND_KEY}, {phase_case()} as phase,
                          count(*) filter (ahead) >= 2 as forward from spots group by all)
        select player, side, phase, count(*) as rounds, count(distinct (series, session, game)) as maps,
               count(*) filter (forward) as forward
        from each group by all order by player, side, phase""", shared)


def operator(con, filters, weapon="Operator", size=250):
    base, shared = held_rounds(filters, weapon)
    heat = rows(con, base + f"""
        select {phase_case()} as phase, floor(x / $size)::int as cx, floor(y / $size)::int as cy,
               count(distinct ({ROUND_KEY})) as rounds
        from spots group by all""", shared | {"size": size})
    return {"sample": sample(con, filters), "holders": holders(con, filters, weapon), "phases": phases(con, filters, weapon),
            "heat": heat, "heatSize": size, "phaseBounds": PHASES, "carry": carry(con, filters, weapon)}


def carry(con, filters, weapon):
    where, params = filters.where()
    return rows(con, f"""
        with mine as (select * from player_rounds where {where}),
        held as (select * from mine where weapon = $weapon),
        games as (select series, session, game, count(distinct player) as holders from held group by all)
        select (select count(distinct ({ROUND_KEY})) from mine) as rounds,
               (select count(distinct ({ROUND_KEY})) from held) as held,
               (select count(*) from games) as games,
               (select count(*) from games where holders > 1) as shared_games""",
                params | {"weapon": weapon})[0]


def evidence(con, filters, ability, cell, league=None):
    where, params = filters.where()
    return rows(con, f"""
        select series, session, game, round, any_value(began)::date::varchar as date, any_value(event) as event,
               (select any_value(t.name) from teams t where t.team = any_value(opponent)) as opponent,
               any_value(won) as won, round(min(c.t), 1) as time
        from player_rounds join casts c using ({ROUND_KEY}, player)
        where {where} and c.ability = $ability and ($league is null or {LEAGUE} = $league)
          and floor(c.x / $cell)::int = $cx and floor(c.y / $cell)::int = $cy
        group by {ROUND_KEY} order by date desc, series, session, game, round""",
                params | {"ability": ability, "league": league, "cell": CELL, "cx": cell[0], "cy": cell[1]})
