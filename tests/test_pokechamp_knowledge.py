"""Offline tests of real PokéChamp data and its effect on the decision path."""

import json

import pytest

from agent.llm import Brain
from agent.pokemon.knowledge import DEFAULT_ROOT, FILES, MAX_REFERENCE_CHARS, PokeChampKnowledge
from agent.pokemon.player import PokemonPlayer
from test_our_agent import FakeProvider, MY6, OPP6, POKEMON, draft_state, lineup_state, turn_state, unwrap


@pytest.fixture
def knowledge_root(tmp_path):
    data = {
        "moves": {"protect": "Protects the user.", "fakeout": "Only usable on the first turn.",
                  "tailwind": "Doubles your team's Speed.", "spore": "Puts the target to sleep."},
        "abilities": {"intimidate": {"name": "Intimidate", "effect": "Lowers opposing Attack."}},
        "items": {"sitrusberry": {"name": "Sitrus Berry", "effect": "Restores HP."}},
    }
    for kind, filename in FILES.items():
        path = tmp_path / "poke_env/data/static" / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data[kind]), encoding="utf-8")
    return tmp_path


def player(answer, root=None):
    provider = FakeProvider(answer)
    log = []
    brain = Brain(provider, log=log.append)
    knowledge = PokeChampKnowledge(root=root, log=log.append)
    return PokemonPlayer(brain, log=log.append, knowledge=knowledge), provider, log


def test_reads_real_pinned_upstream_json_without_importing_upstream_player(monkeypatch, tmp_path):
    # This is deliberately not a mock: the submodule must be initialized for CI.
    path = DEFAULT_ROOT / "poke_env/data/static/moves/moves_effect.json"
    assert path.is_file(), "Initialize vendor/pokechamp with git submodule update --init"
    raw = json.loads(path.read_text())
    monkeypatch.chdir(tmp_path)  # resource resolution must not depend on cwd
    knowledge = PokeChampKnowledge(enabled=True, log=lambda _: None)
    result = knowledge.for_decision([{"ability": "Intimidate", "item": "Sitrus Berry"}],
                                    move_ids=["Fake Out", "Protect"])
    assert result["status"] == "ready"
    assert result["moves"]["fakeout"] == " ".join(raw["fakeout"].split())
    assert "intimidate" in result["abilities"] and "sitrusberry" in result["items"]
    assert "not the upstream VGC player or minimax" in result["scope"]


def test_reference_contains_only_supplied_known_ids_and_is_bounded(knowledge_root):
    knowledge = PokeChampKnowledge(knowledge_root)
    result = knowledge.for_decision([
        {"species": "Incineroar"},  # species alone must not disclose a set
        {"moves": ["Protect"], "secret_opponent_set": {"moves": ["Spore"]}},
    ])
    assert set(result["moves"]) == {"protect"}
    assert not result["abilities"] and not result["items"]
    # Many unusually long descriptions still cannot flood the prompt.
    path = knowledge_root / "poke_env/data/static/moves/moves_effect.json"
    path.write_text(json.dumps({f"move{i}": "long description " * 100 for i in range(100)}))
    knowledge = PokeChampKnowledge(knowledge_root)
    result = knowledge.for_decision(move_ids=[f"move{i}" for i in range(100)])
    assert len(json.dumps(result, ensure_ascii=False)) <= MAX_REFERENCE_CHARS
    assert len(result["moves"]) <= 20


def test_missing_and_malformed_data_preserve_usable_categories(knowledge_root, tmp_path):
    path = knowledge_root / "poke_env/data/static/moves/moves_effect.json"
    path.write_text("{not valid JSON")
    logs = []
    knowledge = PokeChampKnowledge(knowledge_root, log=logs.append)
    result = knowledge.for_decision([{"ability": "Intimidate"}], move_ids=["protect"])
    assert result["status"] == "partial" and not result["moves"]
    assert result["abilities"]["intimidate"] == "Lowers opposing Attack."
    assert any("JSONDecodeError" in item for item in result["issues"])
    assert len(logs) == 1
    unavailable = PokeChampKnowledge(tmp_path / "missing", log=logs.append)
    assert unavailable.for_decision(move_ids=["protect"])["status"] == "unavailable"


def test_missing_knowledge_does_not_block_llm_or_nonbaseline_draft(tmp_path):
    def answer(payload, *_):
        assert payload["pokechamp_reference"]["status"] == "unavailable"
        return {"card_id": payload["candidates_ranked_by_code"][1]["card_id"], "reasoning_summary": "Team fit."}

    agent, provider, logs = player(answer, tmp_path / "missing")
    result = unwrap(agent.choose_action(draft_state(), POKEMON))
    request = provider.requests[0][1]
    assert result.action_id == "draft_pick:" + request["candidates_ranked_by_code"][1]["card_id"]
    assert result.action_id != "draft_pick:" + request["code_baseline"]
    assert any("unavailable" in line for line in logs)


def test_real_knowledge_reaches_draft_preview_and_turn_llm_and_model_can_override():
    seen = {}

    def answer(payload, kind, *_):
        ref = payload["pokechamp_reference"]
        assert ref["status"] == "ready" and ref["moves"]
        seen[kind] = payload
        if kind == "draft_pick":
            assert "intimidate" in ref["abilities"]
            return {"card_id": payload["candidates_ranked_by_code"][1]["card_id"], "reasoning_summary": "Team fit."}
        if kind == "select_lineup":
            baseline = payload["code_baseline"]
            # Explicitly choose different leads; validated by the existing builder.
            leads = [s for s in baseline["bring"] if s not in baseline["leads"]]
            return {"bring": baseline["bring"], "leads": leads, "reasoning_summary": "Alternative opening."}
        assert "protect" in ref["moves"] and "fakeout" in ref["moves"]
        # The real upstream Protect description informs a valid support choice.
        assert "consecutively" in ref["moves"]["protect"]
        return {"slot_0": "3:1", "slot_1": "3:null", "reasoning_summary": "Parting Shot and Protect."}

    agent, provider, _ = player(answer)
    draft = unwrap(agent.choose_action(draft_state(), POKEMON))
    preview = unwrap(agent.choose_action(lineup_state(MY6, OPP6), POKEMON))
    turn = unwrap(agent.choose_action(turn_state(), POKEMON))
    assert len(provider.requests) == 3  # no repair/fallback masked the model answer
    assert draft.action_id != "draft_pick:" + seen["draft_pick"]["code_baseline"]
    assert preview["leads"] != seen["select_lineup"]["code_baseline"]["leads"]
    assert turn == {"type": "doubles_turn", "slot_0": {"type": "move", "move_id": "partingshot", "target": 1},
                    "slot_1": {"type": "move", "move_id": "protect"}}


def test_reference_cannot_bypass_existing_two_slot_switch_validation(knowledge_root):
    def answer(payload, kind, *_):
        assert payload["pokechamp_reference"]["status"] == "ready"
        # Both menus include Flutter Mane, but both slots may not choose it.
        return {"slot_0": "0:null", "slot_1": "0:null", "reasoning_summary": "Invalid duplicate."}

    agent, provider, logs = player(answer, knowledge_root)
    state = turn_state()
    state.raw["observation"]["force_switch"] = [True, True]
    for slot in state.legal_actions[0].input["action"]["slots"]:
        slot["force_switch"] = True
        slot["options"] = [option for option in slot["options"] if option["type"] == "switch"]
    result = unwrap(agent.choose_action(state, POKEMON))
    assert len(provider.requests) == 2
    assert not (result["slot_0"].get("species") == result["slot_1"].get("species") == "fluttermane")
    assert any("both slots cannot switch" in line for line in logs)


def test_disabled_reference_has_explicit_status_without_loading_files(monkeypatch, tmp_path):
    monkeypatch.setenv("POKECHAMP_KNOWLEDGE", "0")
    knowledge = PokeChampKnowledge(tmp_path / "does-not-exist")
    assert knowledge.for_decision(move_ids=["protect"])["status"] == "disabled"
    assert not knowledge.issues
