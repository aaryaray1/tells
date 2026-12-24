from dataclasses import dataclass

KINDS = ("placeable", "recon", "smoke", "stall", "flash", "other")


@dataclass(frozen=True)
class Ability:
    name: str
    agent: str | None
    kind: str


CATALOGUE = {
    "aftershock": Ability("Aftershock", "Breach", "stall"),
    "alarmbot": Ability("Alarmbot", "Killjoy", "placeable"),
    "annihilation": Ability("Annihilation", "Deadlock", "other"),
    "arc-rose": Ability("Arc Rose", "Vyse", "placeable"),
    "armageddon": Ability("Armageddon", "Tejo", "stall"),
    "barrier-mesh": Ability("Barrier Mesh", "Deadlock", "placeable"),
    "barrier-orb": Ability("Barrier Orb", "Sage", "placeable"),
    "blast-pack": Ability("Blast Pack", "Raze", "other"),
    "blaze": Ability("Blaze", "Phoenix", "smoke"),
    "blindside": Ability("Blindside", "Yoru", "flash"),
    "boom-bot": Ability("Boom Bot", "Raze", "recon"),
    "cascade": Ability("Cascade", "Harbor", "smoke"),
    "cloudburst": Ability("Cloudburst", "Jett", "smoke"),
    "contingency": Ability("Contingency", "Iso", "smoke"),
    "cove": Ability("Cove", "Harbor", "smoke"),
    "curveball": Ability("Curveball", "Phoenix", "flash"),
    "cyber-cage": Ability("Cyber Cage", "Cypher", "placeable"),
    "dark-cover": Ability("Dark Cover", "Omen", "smoke"),
    "dimensional-drift": Ability("Dimensional Drift", "Yoru", "other"),
    "dizzy": Ability("Dizzy", "Gekko", "flash"),
    "double-tap": Ability("Double Tap", "Iso", "other"),
    "fakeout": Ability("Fakeout", "Yoru", "flash"),
    "fast-lane": Ability("Fast Lane", "Neon", "smoke"),
    "fault-line": Ability("Fault Line", "Breach", "stall"),
    "flash-drive": Ability("FLASH/drive", "KAY/O", "flash"),
    "flashpoint": Ability("Flashpoint", "Breach", "flash"),
    "frag-ment": Ability("FRAG/ment", "KAY/O", "stall"),
    "from-the-shadows": Ability("From the Shadows", "Omen", "other"),
    "gatecrash": Ability("Gatecrash", "Yoru", "other"),
    "gravity-well": Ability("Gravity Well", "Astra", "stall"),
    "gravnet": Ability("GravNet", "Deadlock", "stall"),
    "guided-salvo": Ability("Guided Salvo", "Tejo", "stall"),
    "guiding-light": Ability("Guiding Light", "Skye", "flash"),
    "haunt": Ability("Haunt", "Fade", "recon"),
    "headhunter": Ability("Headhunter", "Chamber", "other"),
    "healing-orb": Ability("Healing Orb", "Sage", "other"),
    "high-gear": Ability("High Gear", "Neon", "other"),
    "high-tide": Ability("High Tide", "Harbor", "smoke"),
    "hot-hands": Ability("Hot Hands", "Phoenix", "stall"),
    "hunter's-fury": Ability("Hunter's Fury", "Sova", "other"),
    "incendiary": Ability("Incendiary", "Brimstone", "stall"),
    "kill-contract": Ability("Kill Contract", "Iso", "other"),
    "lockdown": Ability("Lockdown", "Killjoy", "stall"),
    "meddle": Ability("Meddle", "Clove", "stall"),
    "mosh-pit": Ability("Mosh Pit", "Gekko", "stall"),
    "nanoswarm": Ability("Nanoswarm", "Killjoy", "placeable"),
    "nebula-dissipate": Ability("Nebula / Dissipate", "Astra", "smoke"),
    "neural-theft": Ability("Neural Theft", "Cypher", "recon"),
    "nightfall": Ability("Nightfall", "Fade", "recon"),
    "not-dead-yet": Ability("Not Dead Yet", "Clove", "other"),
    "nova-pulse": Ability("Nova Pulse", "Astra", "stall"),
    "null-cmd": Ability("NULL/cmd", "KAY/O", "other"),
    "orbital-strike": Ability("Orbital Strike", "Brimstone", "stall"),
    "owl-drone": Ability("Owl Drone", "Sova", "recon"),
    "paint-shells": Ability("Paint Shells", "Raze", "stall"),
    "paranoia": Ability("Paranoia", "Omen", "flash"),
    "pick-me-up": Ability("Pick-me-up", "Clove", "other"),
    "poison-cloud": Ability("Poison Cloud", "Viper", "smoke"),
    "prowler": Ability("Prowler", "Fade", "recon"),
    "razorvine": Ability("Razorvine", "Vyse", "placeable"),
    "reckoning": Ability("Reckoning", "Harbor", "stall"),
    "recon-bolt": Ability("Recon Bolt", "Sova", "recon"),
    "regrowth": Ability("Regrowth", "Skye", "other"),
    "relay-bolt": Ability("Relay Bolt", "Neon", "stall"),
    "rendezvous": Ability("Rendezvous", "Chamber", "other"),
    "resurrection": Ability("Resurrection", "Sage", "other"),
    "rolling-thunder": Ability("Rolling Thunder", "Breach", "stall"),
    "ruse": Ability("Ruse", "Clove", "smoke"),
    "seekers": Ability("Seekers", "Skye", "recon"),
    "seize": Ability("Seize", "Fade", "stall"),
    "shear": Ability("Shear", "Vyse", "placeable"),
    "shock-bolt": Ability("Shock Bolt", "Sova", "other"),
    "showstopper": Ability("Showstopper", "Raze", "other"),
    "shrouded-step": Ability("Shrouded Step", "Omen", "other"),
    "sky-smoke": Ability("Sky Smoke", "Brimstone", "smoke"),
    "slow-orb": Ability("Slow Orb", "Sage", "stall"),
    "snake-bite": Ability("Snake Bite", "Viper", "stall"),
    "sonic-sensor": Ability("Sonic Sensor", "Deadlock", "placeable"),
    "special-delivery": Ability("Special Delivery", "Tejo", "stall"),
    "spycam": Ability("Spycam", "Cypher", "placeable"),
    "stars": Ability("Stars", "Astra", "placeable"),
    "stealth-drone": Ability("Stealth Drone", "Tejo", "recon"),
    "steel-garden": Ability("Steel Garden", "Vyse", "stall"),
    "stim-beacon": Ability("Stim Beacon", "Brimstone", "other"),
    "tailwind": Ability("Tailwind", "Jett", "other"),
    "thrash": Ability("Thrash", "Gekko", "recon"),
    "toxic-screen": Ability("Toxic Screen", "Viper", "smoke"),
    "trademark": Ability("Trademark", "Chamber", "placeable"),
    "trailblazer": Ability("Trailblazer", "Skye", "recon"),
    "trapwire": Ability("Trapwire", "Cypher", "placeable"),
    "turret": Ability("Turret", "Killjoy", "placeable"),
    "undercut": Ability("Undercut", "Iso", "other"),
    "updraft": Ability("Updraft", "Jett", "other"),
    "viper's-pit": Ability("Viper's Pit", "Viper", "smoke"),
    "wingman": Ability("Wingman", "Gekko", "recon"),
    "zero-point": Ability("ZERO/point", "KAY/O", "recon"),
}


def describe(ability_id: str) -> Ability:
    if ability_id in CATALOGUE:
        return CATALOGUE[ability_id]
    return Ability(ability_id.replace("-", " ").title(), None, "other")


def ids_of(kind: str) -> frozenset[str]:
    if kind not in KINDS:
        raise ValueError(f"Unknown ability kind: {kind}")
    return frozenset(ability_id for ability_id, ability in CATALOGUE.items() if ability.kind == kind)