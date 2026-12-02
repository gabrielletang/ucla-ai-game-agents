"""Offline regressions for observed doubles mechanics and possible attack scenarios."""

from copy import deepcopy

import pytest

from agent.pokemon.battle import TurnAnalysis
from agent.pokemon.calc import to_id


def mon(name, **extra):
    return {"species": name, "current_hp_fraction": 1.0, "fainted": False, **extra}


def card(name, moves, **extra):
    return {"species": name, "moves": moves, "level": 50, "evs": {}, "ivs": {}, **extra}


def analysis(*, fields=None, mine=None, foes=None, cards=None, memory=None, turn=1, forced=None):
    obs = {"turn": turn, "fields": fields or [], "active_pokemon": mine or [mon("Tornadus", ability="Prankster"), mon("Iron Hands")],
           "opponent_active_pokemon": foes or [mon("Indeedee-F"), mon("Pelipper")], "force_switch": forced or [False, False]}
    template = {"slots": [{"slot": i, "options": [{"type": "pass"}]} for i in (0, 1)]}
    return TurnAnalysis(template, obs, {to_id(c["species"]): c for c in cards or []}, memory if memory is not None else {})


def option(mid, targets):
    return {"type": "move", "move_id": mid, "targets": targets}


def targets(row):
    return {r["target"]: r for r in row["targets"]}


def test_psychic_terrain_blocks_prankster_per_target_not_whole_move():
    battle = analysis(fields={"PSYCHIC_TERRAIN": 1})
    row = battle.evaluate_move(0, option("taunt", [1, 2]))
    assert row["priority"] == 1
    assert "Psychic Terrain" in targets(row)[1]["blocked_reason"]
    assert targets(row)[2]["blocked_reason"] is None
    assert row["best_target"] == 2
    assert battle.board()["field"]["terrain"] == "psychicterrain"


@pytest.mark.parametrize("foe,blocked", [
    (mon("Pelipper"), False),
    (mon("Rotom-Wash", ability="Levitate"), False),
    (mon("Indeedee-F", item="Air Balloon"), False),
    (mon("Pelipper", is_grounded=True), True),
    (mon("Indeedee-F", grounded=False), False),
])
def test_priority_uses_visible_grounding_or_reasonable_inference(foe, blocked):
    battle = analysis(fields=["PSYCHIC_TERRAIN"], foes=[foe, None])
    row = battle.evaluate_move(0, option("taunt", [1]))
    assert bool(targets(row)[1]["blocked_reason"]) is blocked


def test_gravity_grounds_flying_target_for_terrain():
    battle = analysis(fields=["PSYCHIC_TERRAIN", "GRAVITY"], foes=[mon("Pelipper"), None])
    assert targets(battle.evaluate_move(0, option("taunt", [1])))[1]["blocked_reason"]


def test_psychic_terrain_does_not_block_ordinary_attacks_or_ally_support():
    battle = analysis(fields=["PSYCHIC_TERRAIN"])
    assert targets(battle.evaluate_move(1, option("wildcharge", [1])))[1]["blocked_reason"] is None
    assert targets(battle.evaluate_move(0, option("helpinghand", [-2])))[-2]["blocked_reason"] is None
    assert targets(battle.evaluate_move(0, option("tailwind", [0])))[0]["blocked_reason"] is None


def test_dark_blocks_prankster_status_but_not_nonprankster_status():
    battle = analysis(foes=[mon("Incineroar"), mon("Pelipper")])
    assert "Dark" in targets(battle.evaluate_move(0, option("taunt", [1])))[1]["blocked_reason"]
    assert targets(battle.evaluate_move(1, option("taunt", [1])))[1]["blocked_reason"] is None


@pytest.mark.parametrize("ability", ["Armor Tail", "Queenly Majesty", "Dazzling"])
def test_known_priority_block_ability_protects_its_partner(ability):
    battle = analysis(foes=[mon("Pelipper"), mon("Farigiraf", ability=ability)])
    row = battle.evaluate_move(0, option("taunt", [1, 2]))
    assert all(r["blocked_reason"] for r in row["targets"])
    assert targets(battle.evaluate_move(1, option("wildcharge", [1])))[1]["blocked_reason"] is None


def test_unrevealed_possible_ability_does_not_hard_block():
    battle = analysis(foes=[mon("Pelipper"), mon("Farigiraf")])
    assert targets(battle.evaluate_move(0, option("taunt", [1])))[1]["blocked_reason"] is None


def test_redirection_and_protect_are_possibilities_not_guaranteed_blocks():
    battle = analysis(foes=[mon("Flutter Mane"), mon("Indeedee-F")], cards=[
        card("Flutter Mane", ["Moonblast", "Protect"]), card("Indeedee-F", ["Follow Me", "Helping Hand", "Psychic"])])
    row = targets(battle.evaluate_move(1, option("wildcharge", [1])))[1]
    assert row["blocked_reason"] is None
    assert any("Possible Protect" in n for n in row["risk_notes"])
    assert any("Possible followme" in n for n in row["risk_notes"])
    assert any("do not bypass" in n for n in row["risk_notes"])
    both = battle.evaluate_move(1, option("wildcharge", [1, 2]))
    assert not both["risk_notes"]
    assert not targets(both)[2]["risk_notes"]  # Indeedee cannot redirect an attack already aimed at it.
    board = battle.board()
    assert board["opponent_tactical_options"][1]["possible_redirection"] == ["followme"]


def test_rage_powder_bypass_and_spread_are_not_marked_as_redirected():
    foes = [mon("Flutter Mane"), mon("Amoonguss")]
    cards = [card("Amoonguss", ["Rage Powder", "Spore"])]
    battle = analysis(mine=[mon("Rillaboom"), mon("Sylveon")], foes=foes, cards=cards)
    assert not targets(battle.evaluate_move(0, option("woodhammer", [1])))[1]["risk_notes"]
    spread = battle.evaluate_move(1, option("hypervoice", [0]))
    assert not any("redirect" in n for n in spread["risk_notes"])


def test_unseen_fist_contact_and_stalwart_do_not_get_incorrect_risk_notes():
    foes = [mon("Flutter Mane"), mon("Indeedee-F")]
    cards = [card("Flutter Mane", ["Protect"]), card("Indeedee-F", ["Follow Me"])]
    battle = analysis(mine=[mon("Urshifu-Rapid-Strike", ability="Unseen Fist"), mon("Duraludon", ability="Stalwart")], foes=foes, cards=cards)
    fist = targets(battle.evaluate_move(0, option("surgingstrikes", [1])))[1]
    assert not any("Protect" in n for n in fist["risk_notes"])
    assert any("followme" in n for n in fist["risk_notes"])
    stalwart = targets(battle.evaluate_move(1, option("flashcannon", [1])))[1]
    assert not any("followme" in n for n in stalwart["risk_notes"])


def test_heavy_slam_shows_actual_target_power_and_damage():
    battle = analysis(mine=[mon("Iron Hands"), None], foes=[mon("Flutter Mane"), None])
    row = battle.evaluate_move(0, option("heavyslam", [1]))
    hit = targets(row)[1]
    assert row["category"] == "Physical" and row["base_power"] != 0
    assert hit["base_power"] == 120
    assert hit["est_damage_pct_of_current_hp"] > 0


def test_visible_focus_fire_helping_hand_and_speed_are_exposed():
    cards = [card("Iron Hands", ["Wild Charge"], ability="Quark Drive", item="Assault Vest", evs={"hp": 252, "atk": 252}, nature="Adamant"),
             card("Flutter Mane", ["Moonblast"], ability="Protosynthesis", evs={"spa": 252, "spe": 252}, nature="Timid"),
             card("Indeedee-F", ["Psychic", "Helping Hand"], ability="Psychic Surge", evs={"spa": 252}, nature="Modest")]
    battle = analysis(fields=["PSYCHIC_TERRAIN"], mine=[mon("Iron Hands"), mon("Tornadus")],
                      foes=[mon("Flutter Mane", effects={"PROTOSYNTHESISSPE": 1}), mon("Indeedee-F")], cards=cards)
    board = battle.board()
    threat = board["my_incoming_threats"][0]
    hits = threat["incoming_known_attacks"]
    assert len(hits) == 2 and all(h["before_our_ordinary_attack_damage_pct"] > 0 for h in hits)
    assert threat["combined_damage_pct_of_current_hp"] > max(h["estimated_damage_pct_of_current_hp"] for h in hits)
    assert abs(threat["combined_damage_pct_of_current_hp"] - sum(h["estimated_damage_pct_of_current_hp"] for h in hits)) <= 1
    supported = threat["possible_helping_hand_attacks"][0]
    assert supported["attacker"] == "Flutter Mane" and supported["helper"] == "Indeedee-F"
    assert supported["estimated_damage_pct_of_current_hp"] > hits[0]["estimated_damage_pct_of_current_hp"]
    assert board["opponent_active"][0]["speed_estimate"] > battle.foes[0].stat("spe")
    without_terrain = analysis(mine=[mon("Iron Hands"), mon("Tornadus")], foes=[mon("Flutter Mane"), mon("Indeedee-F")], cards=cards)
    assert hits[1]["estimated_damage_pct_of_current_hp"] > without_terrain.board()["my_incoming_threats"][0]["incoming_known_attacks"][1]["estimated_damage_pct_of_current_hp"]


def test_trick_room_changes_pre_action_threat_without_removing_total_threat():
    cards = [card("Iron Hands", ["Wild Charge"]), card("Flutter Mane", ["Moonblast"])]
    battle = analysis(fields=["TRICK_ROOM"], mine=[mon("Iron Hands"), None], foes=[mon("Flutter Mane"), None], cards=cards)
    threat = battle.board()["my_incoming_threats"][0]
    assert threat["combined_damage_pct_of_current_hp"] > 0
    assert threat["combined_before_our_ordinary_attack_pct"] == 0


def test_forced_replacement_does_not_clear_other_slots_last_protect():
    memory = {"last_moves": {0: "protect"}, "on_field": {0: {"species": "tornadus", "since": 1}}}
    battle = analysis(turn=2, forced=[False, True], memory=memory)
    board = battle.board()
    assert board["decision_type"] == "forced_replacement" and board["forced_switch_slots"] == [1]
    assert "does not consume" in board["replacement_note"]
    battle.remember({"slot_0": {"type": "pass"}, "slot_1": {"type": "switch", "species": "Sylveon"}})
    assert memory["last_moves"][0] == "protect"


def test_fake_out_and_empty_friendly_slot_are_explicit_target_blocks():
    memory = {"on_field": {0: {"species": "incineroar", "since": 1}}}
    battle = analysis(turn=3, mine=[mon("Incineroar"), None], foes=[mon("Indeedee-F"), None], memory=memory)
    row = targets(battle.evaluate_move(0, option("fakeout", [1, -2])))
    assert "first turn" in row[1]["blocked_reason"]
    assert row[-2]["blocked_reason"]
    empty_foe = battle.evaluate_move(0, option("fakeout", [2]))
    assert empty_foe["blocked_reason"] and targets(empty_foe)[2]["blocked_reason"]
    ordinary = targets(battle.evaluate_move(0, option("flareblitz", [2, -2])))
    assert ordinary[2]["blocked_reason"] is None  # Opposing empty slots may auto-retarget.
    assert ordinary[-2]["blocked_reason"] is not None


def test_visible_state_is_not_mutated_by_board_analysis():
    battle = analysis(fields=["PSYCHIC_TERRAIN"], foes=[mon("Flutter Mane"), mon("Indeedee-F")])
    before = deepcopy(battle.obs)
    battle.board()
    battle.evaluate_move(0, option("taunt", [1, 2]))
    assert battle.obs == before
