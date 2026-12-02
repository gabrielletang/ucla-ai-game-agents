"""Team-preview regressions use general matchup mechanics, not named opponents."""

import pytest

from agent.pokemon.calc import Mon, estimate_damage
from agent.pokemon.draft import _physical_share, _preview_hit, lead_pair_rankings, matchup_matrix, profile, recommend_lineup


def fighter(name, types=("Normal",), *, hp=90, atk=100, defense=90, spa=100, spd=90, spe=80,
            moves=("Tackle",), ability="", item=""):
    return Mon(name, types=types, base={"hp": hp, "atk": atk, "def": defense, "spa": spa, "spd": spd, "spe": spe},
               moves=moves, ability=ability, item=item, known_set=True)


def test_pixilate_profile_counts_fairy_coverage_stab_and_ability_boost():
    card = {"card_id": "fairy", "species": "Sylveon", "moves": ["Hyper Voice"], "ability": "Pixilate"}
    pixilate = profile(card)
    normal = profile({**card, "ability": "Cute Charm"})
    assert {"Dragon", "Dark", "Fighting"} <= set(pixilate["coverage"])
    assert not normal["coverage"]
    assert pixilate["offense"] == pytest.approx(normal["offense"] * 1.5 * 1.2, abs=0.15)


def test_pixilate_is_not_assessed_as_immune_against_ghosts_in_preview():
    attacker = fighter("converted-specialist", types=("Fairy",), ability="Pixilate", moves=("Hyper Voice",))
    foes = [fighter("ghost-a", types=("Ghost", "Fairy")), fighter("ghost-b", types=("Water", "Ghost"))]
    assert all(cell["deal"] > 0 for cell in matchup_matrix([attacker], foes)[0])


@pytest.mark.parametrize("move_name,style", [("Heavy Slam", "physical"), ("Heat Crash", "physical"),
                                             ("Low Kick", "physical"), ("Grass Knot", "special")])
def test_weight_based_attacks_are_included_in_draft_profiles(move_name, style):
    card = {"card_id": "weight-user", "species": "Iron Hands", "moves": [move_name]}
    p = profile(card)
    assert p["offense"] > 0
    assert p["coverage"] and p["style"] == style
    assert _physical_share(p["_mon"]) == (1 if style == "physical" else 0)


def test_preview_uses_exact_weight_damage_instead_of_neutral_profile_power():
    attacker = Mon("Iron Hands", moves=["Heavy Slam"], known_set=True)
    light = Mon("Flutter Mane", known_set=True)
    heavy = Mon("Iron Hands", known_set=True)
    light_damage = _preview_hit(attacker, light)
    heavy_damage = _preview_hit(attacker, heavy)
    assert light_damage == estimate_damage(attacker, light, "Heavy Slam")["pct"] > 0
    assert heavy_damage == estimate_damage(attacker, heavy, "Heavy Slam")["pct"] > 0
    assert light_damage > heavy_damage
    assert matchup_matrix([attacker], [light])[0][0]["deal"] == round(light_damage, 2)


def test_survivable_lead_pair_outscores_two_slow_glass_cannons():
    mine = [
        fighter("glass-fighting", ("Fighting",), hp=40, atk=160, defense=40, spa=60, spd=40, spe=40,
                moves=("Close Combat",)),
        fighter("glass-electric", ("Electric",), hp=40, atk=60, defense=40, spa=160, spd=40, spe=40,
                moves=("Thunderbolt",)),
        fighter("bulky-steel", ("Steel",), hp=130, atk=130, defense=110, spa=60, spd=120,
                moves=("Iron Head",)),
        fighter("bulky-poison", ("Poison",), hp=130, atk=60, defense=110, spa=130, spd=120,
                moves=("Sludge Bomb",)),
        fighter("support", atk=60, spa=60, moves=("Tailwind", "Tackle")),
        fighter("backup", hp=80, atk=60, spa=60, defense=80, spd=80),
    ]
    foes = [fighter("fast-fairy", ("Fairy",), spa=130, spe=140, moves=("Moonblast",)),
            fighter("fast-psychic", ("Psychic",), spa=130, spe=130, moves=("Psychic", "Helping Hand"))]
    ranked = lead_pair_rankings(mine, foes)
    risky = next(p for p in ranked if p["leads"] == [0, 1])
    safe = next(p for p in ranked if p["leads"] == [2, 3])
    assert risky["worst_potential_early_kos"] == 2
    assert safe["worst_potential_early_kos"] == 0
    assert safe["score"] > risky["score"]
    bring, leads, values = recommend_lineup(mine, foes, [{"tags": []}] * len(mine))
    assert leads == [2, 3]
    assert len(bring) == len(set(bring)) == 4
    assert set(leads) <= set(bring) and len(values) == 6


def test_focus_fire_is_exposed_even_when_individual_hits_are_not_lethal():
    mine = [fighter("slow-a", hp=90, spd=90, spe=30), fighter("slow-b", hp=90, spd=90, spe=30)]
    foes = [fighter("fast-a", spa=130, spe=140, moves=("Hyper Beam",)),
            fighter("fast-b", spa=130, spe=130, moves=("Hyper Beam",))]
    matrix = matchup_matrix(mine, foes)
    assert all(0.5 < c["take"] < 1.0 for row in matrix for c in row)
    scenario = lead_pair_rankings(mine, foes)[0]
    assert scenario["worst_potential_early_kos"] == 2
    assert all(d > 1 for d in scenario["worst_early_focus_damage"])


def test_helping_hand_consumes_the_helpers_turn_instead_of_adding_three_attacks():
    mine = [fighter("slow-a", hp=130, spd=120, spe=30), fighter("slow-b", hp=130, spd=120, spe=30)]
    attacker = fighter("attacker", spa=130, spe=140, moves=("Hyper Beam",))
    helper = fighter("helper", spa=40, spe=130, moves=("Helping Hand", "Tackle"))
    alone = matchup_matrix([mine[0]], [attacker])[0][0]["take"]
    scenario = lead_pair_rankings(mine, [attacker, helper])[0]
    # Rounding in matchup_matrix loses at most 0.005 before the 1.5 multiplier.
    assert scenario["worst_early_focus_damage"][0] == pytest.approx(alone * 1.5, abs=0.01)


def test_intimidate_bonus_depends_on_physical_threats():
    mine = [fighter("intimidator", ability="Intimidate"), fighter("otherwise-identical"), fighter("partner")]

    def gap(moves):
        foes = [fighter("foe-a", moves=moves), fighter("foe-b", moves=moves)]
        rows = {tuple(p["leads"]): p["score"] for p in lead_pair_rankings(mine, foes)}
        return rows[(0, 2)] - rows[(1, 2)]

    assert gap(("Psychic", "Thunderbolt")) == pytest.approx(0)
    assert gap(("Body Slam",)) > 0


def test_fake_out_support_is_not_rewarded_into_grounded_psychic_terrain():
    # Psychic Terrain blocks Fake Out into both grounded targets; compare
    # against otherwise identical Pokémon with only the ordinary attack.
    mine = [fighter("fakeout-user", moves=("Tackle", "Fake Out")), fighter("ordinary", moves=("Tackle",)),
            fighter("partner", moves=("Tackle",))]
    foes = [fighter("terrain-setter", ability="Psychic Surge"), fighter("grounded-foe")]
    rows = {tuple(p["leads"]): p["score"] for p in lead_pair_rankings(mine, foes)}
    assert rows[(0, 2)] == pytest.approx(rows[(1, 2)])


def test_no_opponent_information_still_returns_a_legal_lineup():
    mine = [fighter(f"own-{i}") for i in range(6)]
    bring, leads, values = recommend_lineup(mine, [], [])
    assert len(bring) == len(set(bring)) == 4
    assert len(leads) == len(set(leads)) == 2 and set(leads) <= set(bring)
    assert len(values) == 6
