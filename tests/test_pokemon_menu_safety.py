from agent.pokemon.player import _slot_menu


def attack_row(**extra):
    return {"kind": "move", "option": 0, "move": "Wild Charge", "category": "Physical", "type": "Electric",
            "base_power": 90, "valid_targets": [1, -2], "targets": [
                {"target": 1, "is": "OPPONENT Gholdengo", "est_damage_pct_of_current_hp": 30},
                {"target": -2, "is": "ALLY (empty)"}], **extra}


def test_empty_ally_attack_is_removed_even_without_damage_annotation():
    menu = _slot_menu([attack_row()])
    assert "0:1" in menu and "0:-2" not in menu


def test_blocked_foe_does_not_remove_valid_other_foe():
    row = attack_row(valid_targets=[1, 2], targets=[
        {"target": 1, "is": "OPPONENT grounded", "blocked_reason": "Psychic Terrain"},
        {"target": 2, "is": "OPPONENT airborne", "risk_notes": ["Possible Protect; not a prediction"]}])
    menu = _slot_menu([row])
    assert "0:1" not in menu and "0:2" in menu and "Possible Protect" in menu["0:2"]


def test_possible_redirection_does_not_hard_block_a_valid_attack():
    row = attack_row(risk_notes=["Follow Me may redirect; opponent may instead attack"])
    assert "0:1" in _slot_menu([row])
