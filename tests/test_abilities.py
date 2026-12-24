from dataclasses import FrozenInstanceError

import pytest

from tells.abilities import CATALOGUE, KINDS, Ability, describe, ids_of


def test_kinds_are_in_coach_order():
    assert KINDS == ("placeable", "recon", "smoke", "stall", "flash", "other")


@pytest.mark.parametrize(
    ("ability_id", "expected"),
    [
        ("trapwire", Ability("Trapwire", "Cypher", "placeable")),
        ("alarmbot", Ability("Alarmbot", "Killjoy", "placeable")),
        ("nanoswarm", Ability("Nanoswarm", "Killjoy", "placeable")),
        ("sonic-sensor", Ability("Sonic Sensor", "Deadlock", "placeable")),
        ("spycam", Ability("Spycam", "Cypher", "placeable")),
        ("recon-bolt", Ability("Recon Bolt", "Sova", "recon")),
        ("dark-cover", Ability("Dark Cover", "Omen", "smoke")),
        ("slow-orb", Ability("Slow Orb", "Sage", "stall")),
        ("curveball", Ability("Curveball", "Phoenix", "flash")),
        ("updraft", Ability("Updraft", "Jett", "other")),
    ],
)
def test_describe_known_abilities(ability_id, expected):
    assert describe(ability_id) == expected
    assert ability_id in ids_of(expected.kind)


@pytest.mark.parametrize(
    ("ability_id", "kind"),
    [
        ("arc-rose", "placeable"),
        ("barrier-mesh", "placeable"),
        ("barrier-orb", "placeable"),
        ("cyber-cage", "placeable"),
        ("razorvine", "placeable"),
        ("shear", "placeable"),
        ("stars", "placeable"),
        ("recon-bolt", "recon"),
        ("stealth-drone", "recon"),
        ("zero-point", "recon"),
        ("high-tide", "smoke"),
        ("poison-cloud", "smoke"),
        ("toxic-screen", "smoke"),
        ("special-delivery", "stall"),
        ("dizzy", "flash"),
        ("paranoia", "flash"),
        ("blast-pack", "other"),
        ("rendezvous", "other"),
    ],
)
def test_scouting_priority_for_multi_purpose_abilities(ability_id, kind):
    assert describe(ability_id).kind == kind


@pytest.mark.parametrize("ability_id", ["future-ability", "", "unknown-id-42"])
def test_describe_unknown_ability(ability_id):
    assert describe(ability_id) == Ability(ability_id.replace("-", " ").title(), None, "other")


def test_abilities_are_frozen():
    with pytest.raises(FrozenInstanceError):
        describe("trapwire").kind = "other"


def test_catalogue_kinds_and_reverse_lookup_are_consistent():
    assert all(ability.kind in KINDS for ability in CATALOGUE.values())
    groups = [ids_of(kind) for kind in KINDS]
    assert all(isinstance(group, frozenset) and group for group in groups)
    assert sum(map(len, groups)) == len(CATALOGUE)
    assert frozenset().union(*groups) == CATALOGUE.keys()
    for kind, group in zip(KINDS, groups):
        assert all(CATALOGUE[ability_id].kind == kind for ability_id in group)


@pytest.mark.parametrize("kind", ["unknown", "Placeable", "", None])
def test_ids_of_rejects_unknown_kinds(kind):
    with pytest.raises(ValueError):
        ids_of(kind)