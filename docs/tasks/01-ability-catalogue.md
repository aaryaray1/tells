# Task 01: ability catalogue

**For:** Junie. Follow `AGENTS.md`.

## Goal
The utility map lets a coach filter by kind of utility, placeables first. Build the lookup that says what kind each ability is.

## Files you may change
- `tells/abilities.py` (new)
- `tests/test_abilities.py` (new)

## Build
1. `KINDS = ("placeable", "recon", "smoke", "stall", "flash", "other")`, in the order a coach should see them.
2. `CATALOGUE`: ability ID to `Ability(name, agent, kind)`, a frozen dataclass. `name` and `agent` are display names.
3. `describe(ability_id) -> Ability`. An unknown ID returns kind `other`, agent `None`, and the ID in title case as its name. It never raises.
4. `ids_of(kind) -> frozenset[str]`. An unknown kind raises `ValueError`.

"Placeable" means it stays where it was put and waits for someone: tripwires, cameras, alarm bots, turrets, traps, standing walls set up in advance. If an ability fits two kinds, use the one a coach would scout it for, and list those choices in your report.

## IDs seen in the data
aftershock, alarmbot, annihilation, arc-rose, armageddon, barrier-mesh, barrier-orb, blast-pack, blaze, blindside, boom-bot, cascade, cloudburst, contingency, cove, curveball, cyber-cage, dark-cover, dimensional-drift, dizzy, double-tap, fakeout, fast-lane, fault-line, flash-drive, flashpoint, frag-ment, from-the-shadows, gatecrash, gravity-well, gravnet, guided-salvo, guiding-light, haunt, headhunter, healing-orb, high-gear, high-tide, hot-hands, hunter's-fury, incendiary, kill-contract, lockdown, meddle, mosh-pit, nanoswarm, nebula-dissipate, neural-theft, nightfall, not-dead-yet, nova-pulse, null-cmd, orbital-strike, owl-drone, paint-shells, paranoia, pick-me-up, poison-cloud, prowler, razorvine, reckoning, recon-bolt, regrowth, relay-bolt, rendezvous, resurrection, rolling-thunder, ruse, seekers, seize, shear, shock-bolt, showstopper, shrouded-step, sky-smoke, slow-orb, snake-bite, sonic-sensor, special-delivery, spycam, stars, stealth-drone, steel-garden, stim-beacon, tailwind, thrash, toxic-screen, trademark, trailblazer, trapwire, turret, undercut, updraft, viper's-pit, wingman, zero-point

If you don't recognise an ID, leave it out and say so. Don't guess its agent.

## Done when
- Tests cover every kind, an unknown ID, an unknown kind, and that every catalogue entry has a valid kind.
- `python -m pytest -q` and `python -m ruff check .` pass.
- Your report lists the ambiguous choices and any IDs you left out.
