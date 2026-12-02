"""Regressions for concrete type, terrain and speed errors found in live play."""
import pytest

from agent.pokemon.calc import Mon, effective_move_type, effective_speed, effective_base_power, estimate_damage, is_grounded, speed_order


def test_pixilate_hyper_voice_hits_ghost_instead_of_false_immunity():
    target = Mon("Flutter Mane", known_set=True)
    normal = Mon("Sylveon", ability="Cute Charm", known_set=True)
    pixilate = Mon("Sylveon", ability="Pixilate", known_set=True)
    assert estimate_damage(normal, target, "hypervoice")["pct"] == 0
    result = estimate_damage(pixilate, target, "hypervoice", spread_hits=2)
    assert effective_move_type(pixilate, "hypervoice") == "Fairy"
    assert result["eff"] == 1 and result["pct"] > 0.2


def test_normal_conversion_has_stab_and_power_bonus():
    target = Mon("Mew", known_set=True)
    plain = Mon("Sylveon", ability="Cute Charm", known_set=True)
    converted = Mon("Sylveon", ability="Pixilate", known_set=True)
    ratio = estimate_damage(converted, target, "hypervoice")["pct"] / estimate_damage(plain, target, "hypervoice")["pct"]
    assert ratio == pytest.approx(1.8, abs=0.02)
    assert effective_move_type(converted, "moonblast") == "Fairy"
    assert effective_move_type(converted, "weatherball") == "Normal"


def test_psychic_terrain_boost_requires_grounded_attacker():
    target = Mon("Iron Hands", known_set=True)
    attacker = Mon("Indeedee-F", ability="Psychic Surge", known_set=True)
    plain = estimate_damage(attacker, target, "psychic")["pct"]
    boosted = estimate_damage(attacker, target, "psychic", terrain="PSYCHIC_TERRAIN")["pct"]
    assert boosted == pytest.approx(plain * 1.3, abs=0.002)
    attacker.item = "airballoon"
    assert estimate_damage(attacker, target, "psychic", terrain="PsychicTerrain")["pct"] == plain


def test_explicit_grounding_overrides_flying_and_items():
    assert not is_grounded(Mon("Tornadus"))
    assert is_grounded(Mon("Tornadus", grounded=True))
    assert not is_grounded(Mon("Indeedee-F", grounded=False))
    assert is_grounded(Mon("Tornadus", item="Iron Ball"))


def test_weather_tailwind_and_trick_room_speed_order():
    swimmer = Mon("Basculegion", ability="Swift Swim", known_set=True)
    fast = Mon("Tornadus", known_set=True)
    assert speed_order(swimmer, fast) == "slower"
    assert speed_order(swimmer, fast, weather="RainDance") == "faster"
    assert speed_order(swimmer, fast, weather="RainDance", trick_room=True) == "slower"
    assert effective_speed(swimmer, weather="RainDance", tailwind=True) == swimmer.stat("spe") * 4


def test_paradox_speed_respects_visible_boost_and_known_highest_stat():
    fast = Mon("Flutter Mane", ability="Protosynthesis", item="Booster Energy", nature="Timid",
               evs={"spe": 252}, known_set=True)
    assert effective_speed(fast) == fast.stat("spe") * 1.5
    attack = Mon("Flutter Mane", ability="Protosynthesis", item="Booster Energy", nature="Modest",
                 evs={"spa": 252}, known_set=True)
    assert effective_speed(attack) == attack.stat("spe")
    # A visible consumed-booster effect remains authoritative after item removal.
    attack.item = ""
    assert effective_speed(attack, effects={"PROTOSYNTHESIS_SPE": 1}) == attack.stat("spe") * 1.5
    unknown = Mon("Flutter Mane", ability="Protosynthesis", item="Booster Energy", known_set=False)
    assert effective_speed(unknown) == unknown.stat("spe")


def test_heavy_slam_is_a_real_steel_attack_against_light_fairy():
    attacker = Mon("Iron Hands", moves=["Heavy Slam"], evs={"atk": 252}, nature="Adamant", known_set=True)
    target = Mon("Flutter Mane", known_set=True)
    assert effective_base_power(attacker, target, "heavyslam") == 120
    result = estimate_damage(attacker, target, "heavyslam")
    assert result["status"] is False and result["eff"] == 2 and result["pct"] > 1
    assert effective_base_power(target, attacker, "heavyslam") == 40
    assert effective_base_power(target, attacker, "grassknot") == 120
