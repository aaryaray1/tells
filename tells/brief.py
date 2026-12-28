from dataclasses import replace
from math import isfinite

from tells import answers, mirror, scout, sites
from tells.backtest import KINDS
from tells.scout import MIN_EXPECTED, MOST_HABITS, Filters, leagues_played, sample

MOST_FIXES = 3
MIN_HELD = 20
MIN_OWN = 10
MIN_SUPPORT = 5

# What must be above zero for a forecast to pass, the independent samples behind it, and what the page prints about it
RULES = {
    "habits": ((("low",), ("leagueLow",)), (("series",), ("players",)), (("gain",), ("leagueGain",), ("habits",), ("rounds",))),
    "sites": ((("generalOverLeague", "low"),), (("generalOverLeague", "series"),),
              tuple(("generalOverLeague", name) for name in ("right", "usual", "rounds"))),
    "smokes": ((("brief", "low"),), (("brief", "series"),), tuple(("brief", name) for name in ("right", "usual", "known"))),
    "fixes": ((("weakest",),), (("behind", "teams"), ("behind", "series")), (("behind", "later"), ("behind", "low"), ("behind", "high"))),
}


def dig(tests, *keys):
    for key in keys:
        tests = tests.get(key) if isinstance(tests, dict) else None
    return tests


def numbers(test, paths):
    found = [dig(test, *path) for path in paths]
    return found if all(isinstance(n, int | float) and isfinite(n) for n in found) else None


def status(part, test):
    """Says whether a forecast passed its check on later matches, failed it, or never had a fair one."""
    needed, support, shown = (numbers(test, paths) for paths in RULES[part])
    if needed is None or support is None or min(support) < MIN_SUPPORT:
        return "untested"
    if min(needed) <= 0:
        return "failed"
    return "held" if shown else "untested"


def check(part, name, league, test):
    found = status(part, test)
    return {"part": part, "name": name, "league": league, "status": found, "test": None if found == "untested" else test}


def checks(tests, name, leagues, our_leagues):
    """Lists every check behind the brief, for the opponent's leagues on this map and for ours."""
    out = []
    for league in leagues:
        out += [check("habits", kind, league, dig(tests, "habits", "brief", kind, league)) for kind in KINDS]
        found = dig(tests, "sites", "leagues", league)
        out.append(check("sites", "sites", league, found if dig(found, "generalOverLeague", "maps", name) else None))
        read = dig(tests, "answers", "leagues", league)
        out.append(check("smokes", "smokes", league, read if dig(read, "brief", "maps", name) else None))
    for league in our_leagues:
        out += [check("fixes", metric, league, dig(tests, "mirror", "metrics", metric, league)) for metric in mirror.METRICS]
    return out


def held(found, part):
    return {(c["name"], c["league"]) for c in found if c["part"] == part and c["status"] == "held"}


def habits(con, filters, passed, weights=None):
    """Takes each player's strongest use of an ability, and says which ones are forecasts that held."""
    best = {}
    for f in scout.utility(con, filters, KINDS, limit=None, weights=weights)["findings"]:
        if f["edge"] is not None and f["edge"] > 0 and f["expected"] >= MIN_EXPECTED:
            forecast = (f["kind"], f["league"]) in passed
            best.setdefault((f["player"], f["ability"]), f | {"forecast": forecast, "expected": f["expected"] if forecast else None})
    return list(best.values())[:MOST_HABITS]


def operator(con, filters):
    """Describes the main Operator player on one side over every map, since one map has too few rounds."""
    everywhere = Filters(filters.team, side=filters.side)
    carried = scout.carry(con, everywhere, "Operator")
    out = {"rounds": carried["rounds"], "held": carried["held"], "maps": carried["games"],
           "sideMaps": sample(con, everywhere)["maps"], "main": None}
    if carried["held"] < MIN_HELD:
        return out
    each = {}
    for holder in scout.holders(con, everywhere):
        one = each.setdefault(holder["player"], {"player": holder["player"], "name": holder["name"], "rounds": 0, "maps": 0})
        one["rounds"] += holder["rounds"]
        one["maps"] += holder["maps"]
    main = max(each.values(), key=lambda p: (p["rounds"], p["player"]))
    times = [p for p in scout.phases(con, everywhere) if p["player"] == main["player"]]
    return out | {"main": main | {"phases": [{k: p[k] for k in ("phase", "rounds", "maps", "forward")} for p in times]}}


def directions(con, filters, early):
    """Names the site other teams planted most after each early lean, beside this team's own count."""
    out = []
    for lean in sites.site_reads(con, filters, early)["leans"]:
        if lean["othersRounds"] < sites.MIN_PEERS:
            continue
        best = max(lean["sites"], key=lambda s: s["othersHits"])
        own = max(lean["sites"], key=lambda s: s["hits"])
        against = lean["rounds"] >= MIN_OWN and own["hits"] > best["hits"]
        out.append({"lean": lean["lean"], "site": best["site"], "call": sites.call(lean), "against": {"site": own["site"], "hits": own["hits"]} if against else None, "hits": best["hits"], "rounds": lean["rounds"], "maps": lean["maps"],
                    "othersHits": best["othersHits"], "othersRounds": lean["othersRounds"], "othersMaps": lean["othersMaps"]})
    return out


def smoke_reads(con, smokes, filters, us, passed):
    if not passed:
        return []
    found = answers.report(con, smokes, filters, us)["answers"]
    keep = ("ability", "agent", "league", "x", "y", "time", "call", "basis", "theirs")
    return [{k: a[k] for k in keep} for a in found if not a["breaks"] and ("smokes", a["league"]) in passed][:answers.MOST_READS]


def fixes(tables, us, passed):
    """Lists our weak spots that are worse than our peers and tend to last."""
    out = []
    for name in mirror.METRICS:
        table = tables[name][tables[name].league.isin([league for metric, league in passed if metric == name])]
        found = mirror.compare(table, mirror.chosen(table, Filters(us)))
        if found["verdict"] == "worse":
            out.append({"metric": name, "matched": found["matched"], "others": found["others"], "peers": found["peers"]})
    return sorted(out, key=lambda f: f["peers"] - f["matched"]["rate"])[:MOST_FIXES]


def report(con, filters, us, tests, early, smokes, tables):
    """Puts one page together from the parts that passed their checks, and says which didn't."""
    both = Filters(filters.team, filters.map)
    leagues, ours = leagues_played(con, both), leagues_played(con, Filters(us))
    found = checks(tests, filters.map, leagues, ours)
    sides = {}
    for side in ("defender", "attacker"):
        one = replace(both, side=side)
        sides[side] = {"sample": sample(con, one), "operator": operator(con, one),
                       "habits": habits(con, one, held(found, "habits"), dig(tests, "habits", "weights"))}
    attack, notes = replace(both, side="attacker"), []
    read, called = [], []
    if filters.map not in sites.SITES:
        notes.append("unlabelled")
    else:
        attacking, passed = leagues_played(con, attack), held(found, "sites")
        if attacking and all(("sites", league) in passed for league in attacking):
            read = directions(con, attack, early)
            notes += [] if read else ["sites"]
        called = smoke_reads(con, smokes, attack, us, held(found, "smokes"))
        notes += ["smokes"] if held(found, "smokes") and not called else []
    sides["attacker"] |= {"sites": read, "smokes": called}
    return {"leagues": leagues, "ourLeagues": ours, "sides": sides, "fixes": fixes(tables, us, held(found, "fixes")),
            "checks": found, "notes": notes, "minHeld": MIN_HELD, "minExpected": MIN_EXPECTED, "minPeers": sites.MIN_PEERS, "at": sites.READ_AT,
            "plantFrom": sites.READ_AT + sites.PLANT_GAP, "centres": sites.SITES.get(filters.map, {})}
