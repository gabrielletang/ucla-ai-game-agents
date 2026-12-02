"""Pokémon VGC doubles draft player: code computes, the LLM decides.

Every decision goes through the model with a code-computed shortlist and a
recommended answer. The model can follow or overrule the recommendation; if it
fails or runs out of time, the code recommendation is played.
"""

from __future__ import annotations

import time
from itertools import product

from altruagent import GameState, LegalAction, WithReasoning
from examples import smoke_agent
from examples.llm import pokemon as starter_pokemon

from ..llm import Brain, object_schema
from .battle import TurnAnalysis
from .calc import Mon, to_id
from .draft import card_mon, matchup_matrix, profile, public, rank_draft, recommend_lineup, seconds_until, lead_pair_rankings
from .knowledge import PokeChampKnowledge

BASE = """You are a strong Pokémon VGC player (Gen 9 doubles, level 50, no Terastallization) controlling one side of a
draft battle. Each request is one decision. The server's options are authoritative: pick only from them.
Our code pre-computes numbers for you (stats, type matchups, estimated damage as % of the target's CURRENT HP,
likely KOs, speed estimates) and a baseline choice. Treat the numbers as good estimates, not certainties.
Only state facts that are in the payload; do not invent moves, abilities or items.
pokechamp_reference contains bounded effect descriptions from PokéChamp's knowledge files, when available.
Use these to assess support moves and interactions; they are reference material, not authoritative game state.
reasoning_summary is PUBLIC (the opponent may read it): one short sentence, no secret plans."""

DRAFT_SYSTEM = BASE + """
This is TEAM BUILDING (draft / team preview), not a battle turn. Write `analysis` FIRST (max 50 words): what team plan
you are building (e.g. Trick Room, Tailwind offense, weather, bulky balance), what the opponent seems to be building,
and why your choice fits. code_score is a rough heuristic; agree with the baseline only when your plan lands there.
At preview assess plausible opposing LEAD PAIRS, especially faster double targeting and Helping Hand + a strong hit.
Do not average away one severe matchup. Keep a plan to survive turn 1 before setting Tailwind or Trick Room.
Psychic Surge can disable Fake Out into grounded foes and Prankster disruption; Intimidate does not weaken special attacks.
Use damaging spread pressure against redirection when appropriate. Do not leave all meaningful damage on the bench."""

SYSTEM = BASE + """
This is a BATTLE TURN. Threat scenarios in the payload are estimates, not predictions or exact simulation.
First consider the opponent simply attacking or double targeting your vulnerable slot; also compare plausible Protect,
redirection and switches. Do not assume a threatened foe will Protect instead of taking a KO first.
Use priority and effective speed, including Tailwind/Trick Room/weather/visible ability boosts; a slower attack does no
damage if its user faints first. Defensive moves or switching can preserve that slot while its partner applies pressure.
Follow Me redirects ordinary single-target attacks; doubling into the partner does NOT bypass it. Ordinary attacks do
NOT break Protect by double targeting. Spread attacks avoid Follow Me but each protected target still blocks its hit.
Psychic Terrain protects GROUNDED opponents from positive-priority moves, including Prankster Taunt. It does not block
your own Tailwind or Protect. Dark opponents are immune to opposing Prankster-boosted status moves.
Use Fake Out only on the user's first turn out, against a target it can affect. Never attack an empty ally slot.
In a replacement phase, pass on the unaffected slot is mandatory: the opponent does not get a free attack there.
An empty opposing active slot does NOT prove they have no reserves. Use only the roster evidence provided.
Write `analysis` FIRST (max 80 words: the immediate threats, viable responses, then your selected line), then the decision.
Each slot has a menu of choice ids ("option:target"), each described in words with the code's numbers. Copy one id per slot.
Make sure the choice you pick matches what your analysis says."""

DRAFT_SHORTLIST = 6
SUPPORT_TAGS = {"redirection", "speed control (Tailwind)", "Trick Room", "sleep", "Intimidate", "Fake Out (flinch turn 1)"}
DRAFT_MAX_SECONDS = 9.0
PREVIEW_MAX_SECONDS = 30.0
TURN_MAX_SECONDS = 20.0
TURN_SAFETY_SECONDS = 10.0


class PokemonPlayer:
    def __init__(self, brain: Brain, log=print, *, knowledge: PokeChampKnowledge | None = None):
        self.brain = brain
        self.log = log
        self.knowledge = knowledge if knowledge is not None else PokeChampKnowledge(log=log)
        self.cards: dict[str, dict] = {}          # card_id -> card (every card ever seen in the pool)
        self.by_species: dict[str, dict] = {}     # species id -> card
        self.my_id: str | None = None
        self.battle_memory: dict = {}
        self.bank_spent = 0.0

    # -- entry point -----------------------------------------------------------------

    def choose_action(self, state: GameState, context):
        obs = state.raw.get("observation") if isinstance(state.raw.get("observation"), dict) else {}
        first = state.legal_actions[0] if state.legal_actions else None
        if first is None:
            raise ValueError("no legal actions")
        if first.action_id == "select_lineup":
            return self._lineup(first, state, obs)
        if first.action_id == "doubles_turn":
            return self._turn(first, state, obs)
        if state.phase == "draft" or first.action_id.startswith("draft_pick:"):
            return self._draft(state, obs)
        return smoke_agent.choose_action(state, None)

    # -- draft -----------------------------------------------------------------------

    def _remember_cards(self, obs: dict) -> None:
        for c in obs.get("available_cards") or []:
            if isinstance(c, dict) and c.get("card_id"):
                self.cards[c["card_id"]] = c
                self.by_species[to_id(c.get("species"))] = c

    def _draft(self, state: GameState, obs: dict):
        started = time.monotonic()
        self._remember_cards(obs)
        if obs.get("current_seat"):
            self.my_id = obs["current_seat"]
        by_card = {a.action_id.split(":", 1)[1]: a for a in state.legal_actions if a.action_id.startswith("draft_pick:")}
        obs = {**obs, "available_card_ids": [c for c in (obs.get("available_card_ids") or by_card) if c in by_card],
               "_known_cards": self.cards}
        ranked, mine, opp = rank_draft(obs, self.my_id or "")
        ranked = [p for p in ranked if p["card_id"] in by_card]
        if not ranked:
            return state.legal_actions[0]
        shortlist = ranked[:DRAFT_SHORTLIST]
        support = next((p for p in ranked[DRAFT_SHORTLIST:] if set(p["tags"]) & SUPPORT_TAGS), None)
        if support and not any(set(p["tags"]) & SUPPORT_TAGS for p in shortlist):
            shortlist = shortlist + [support]
        fallback = by_card[shortlist[0]["card_id"]]
        left = seconds_until(obs.get("decision_deadline_at"))
        budget = DRAFT_MAX_SECONDS if left is None else min(DRAFT_MAX_SECONDS, left - 3.0 - (time.monotonic() - started))
        payload = {
            "decision": "draft_pick",
            "how_it_works": "Snake draft, 6 picks each from a shared pool; you will bring 4 of your 6 to a doubles battle.",
            "picks_remaining": obs.get("picks_remaining"),
            "my_roster": [public(p) for p in mine],
            "opponent_roster": [public(p) for p in opp],
            "candidates_ranked_by_code": [public(p) for p in shortlist],
            "code_baseline": shortlist[0]["card_id"],
            "guidance": "code_score is a rough single-number heuristic. Decide with a TEAM plan in mind (e.g. Trick Room, "
                        "Tailwind offense, weather, balance): cover shared weaknesses, mix physical and special, keep speed "
                        "control and Fake Out/Intimidate support, and consider denying a card the opponent clearly needs.",
        }
        payload["pokechamp_reference"] = self.knowledge.for_decision(
            payload["candidates_ranked_by_code"] + payload["my_roster"] + payload["opponent_roster"])
        ids = [p["card_id"] for p in shortlist]

        def build(ans):
            cid = ans.get("card_id")
            if cid not in by_card:
                raise ValueError(f"card_id must be one of {ids}")
            return by_card[cid]

        if budget < 2.5:
            self.log("[pokemon] draft: no time for the model, playing code pick")
            return WithReasoning(fallback, "Best available fit for the team.")
        value, ans = self.brain.ask(kind="draft_pick", system=DRAFT_SYSTEM, payload=payload,
                                    schema=object_schema({"analysis": {"type": "string"},
                                                          "card_id": {"type": "string", "enum": ids},
                                                          "reasoning_summary": {"type": "string"}}),
                                    build=build, budget=budget)
        if value is None:
            self.log(f"[pokemon] draft: FALLBACK to code pick {shortlist[0]['species']}")
            return WithReasoning(fallback, "Best available fit for the team.")
        pick = next(p for p in shortlist if p["card_id"] == value.action_id.split(":", 1)[1])
        self.log(f"[pokemon] draft: picked {pick['species']} (code #1 was {shortlist[0]['species']}) | {ans.get('analysis', '')}")
        return WithReasoning(value, str(ans.get("reasoning_summary") or "")[:200])

    # -- team preview ----------------------------------------------------------------

    def _mon_for(self, entry) -> tuple[str, Mon]:
        name = entry if isinstance(entry, str) else (entry.get("species") or entry.get("name"))
        card = self.by_species.get(to_id(name))
        if card:
            return name, card_mon(card)
        types = entry.get("types") if isinstance(entry, dict) else None
        base = entry.get("base_stats") if isinstance(entry, dict) else None
        return name, Mon(name, types=types, base=base if base and "…" not in base else None)

    def _lineup(self, action: LegalAction, state: GameState, obs: dict):
        choice = starter_pokemon.lineup_choice(action, state)  # validated builder + safe fallback
        roster = list(dict.fromkeys(action.input["action"]["roster"]))
        mine = [self._mon_for(next((e for e in obs.get("your_roster") or [] if isinstance(e, dict)
                                    and to_id(e.get("species")) == to_id(s)), s))[1] for s in roster]
        opp_entries = obs.get("opponent_roster") or []
        opp = [self._mon_for(e) for e in opp_entries]
        opp_names, opp_mons = [n for n, _ in opp], [m for _, m in opp]
        my_profiles = [profile(self.by_species[to_id(s)]) if to_id(s) in self.by_species else
                       {"tags": [], "species": s} for s in roster]
        try:
            bring_i, lead_i, values = recommend_lineup(mine, opp_mons, my_profiles)
            rec = {"type": "select_lineup", "bring": [roster[i] for i in bring_i], "leads": [roster[i] for i in lead_i]}
            choice.build(rec)
        except Exception as exc:  # never let analysis break the decision
            self.log(f"[pokemon] lineup analysis failed: {exc}")
            rec, values = choice.fallback(), [0] * len(roster)
        matrix = matchup_matrix(mine, opp_mons) if opp_mons else []
        payload = {
            "decision": "select_lineup",
            "rules": "Choose 4 of your 6 to bring and 2 of those 4 to lead.",
            "my_roster": [{"species": s, **{k: v for k, v in public(p).items() if k in ("item", "ability", "moves", "types", "stats", "tags")},
                           "code_value_vs_their_team": values[i]} for i, (s, p) in enumerate(zip(roster, my_profiles))],
            "opponent_roster": [{"species": n, "types": m.types, "speed_estimate": int(m.stat("spe")),
                                 **({"item": self.by_species[to_id(n)].get("item"), "ability": self.by_species[to_id(n)].get("ability"),
                                     "moves": self.by_species[to_id(n)].get("moves")} if to_id(n) in self.by_species else {})}
                                for n, m in zip(opp_names, opp_mons)],
            "matchups": "matrix[my_i][their_j] = {deal: my best hit on them, take: their best hit on me (fraction of max HP), outspeeds}",
            "matrix": matrix,
            "code_baseline": rec,
            "lead_pair_candidates": lead_pair_rankings(mine, opp_mons, my_profiles)[:5],
            "guidance": "Compare likely opposing lead pairs and the risk of losing a member before it acts. "
                        "Support only helps if it works against their abilities/terrain. Heuristic rankings are candidates, not commands.",
        }
        payload["pokechamp_reference"] = self.knowledge.for_decision(payload["my_roster"] + payload["opponent_roster"])
        schema_species = {"type": "array", "items": {"type": "string", "enum": roster}}
        value, ans = self.brain.ask(kind="select_lineup", system=DRAFT_SYSTEM, payload=payload,
                                    schema=object_schema({"analysis": {"type": "string"}, "bring": schema_species, "leads": schema_species,
                                                          "reasoning_summary": {"type": "string"}}),
                                    build=choice.build, budget=PREVIEW_MAX_SECONDS)
        if value is None:
            self.log(f"[pokemon] lineup: FALLBACK to code lineup {rec}")
            return WithReasoning(rec, "Lineup chosen for the matchup.")
        self.log(f"[pokemon] lineup: bring {value['bring']} lead {value['leads']} (code: {rec['bring']} / {rec['leads']}) | {ans.get('analysis', '')}")
        return WithReasoning(value, str(ans.get("reasoning_summary") or "")[:200])

    # -- battle turns ----------------------------------------------------------------

    def _turn(self, action: LegalAction, state: GameState, obs: dict):
        started = time.monotonic()
        choice = starter_pokemon.doubles_choice(action, state)  # validated builder + safe fallback
        template = action.input["action"]
        cards = self.by_species
        try:
            analysis = TurnAnalysis(template, obs, cards, self.battle_memory)
            annotated = analysis.annotate(cards)
            plan = analysis.plan(annotated)
            plan_action = choice.build(plan)
        except Exception as exc:
            self.log(f"[pokemon] turn analysis failed ({exc}); using starter fallback")
            return WithReasoning(choice.fallback(), "Default move.")

        clock = obs.get("clock") or {}
        decision_left = clock.get("decision_seconds_left") or 55
        bank_left = clock.get("bank_seconds_left") or max(30.0, 420 - self.bank_spent)
        budget = min(TURN_MAX_SECONDS, decision_left - TURN_SAFETY_SECONDS, bank_left / 7) - (time.monotonic() - started)
        result, ans = None, None
        if budget >= 3.0:
            menus = [_slot_menu(rows) for rows in annotated]
            while len(menus) < 2:
                menus.append({"null:null": "pass"})
            baseline = {f"slot_{i}": _choice_id(plan[f"slot_{i}"]) for i in (0, 1)}
            # Preserve a legal fallback when every option is ineffective, but
            # never reinsert a blocked target while safe menu choices exist.
            for i in (0, 1):
                if not menus[i]:
                    menus[i][baseline[f"slot_{i}"]] = "only available code fallback"
            if any(baseline[f"slot_{i}"] not in menus[i] for i in (0, 1)):
                ordered = [[cid for cid in [baseline[f"slot_{i}"], *menus[i]] if cid in menus[i]] for i in (0, 1)]
                found_joint_choice = False
                for pair in product(*ordered):
                    proposed = {f"slot_{i}": _parse_choice_id(cid) for i, cid in enumerate(pair)}
                    try:
                        candidate_action = choice.build(proposed)
                    except (ValueError, TypeError):
                        continue
                    plan, plan_action = proposed, candidate_action
                    baseline = {f"slot_{i}": cid for i, cid in enumerate(pair)}
                    found_joint_choice = True
                    break
                if not found_joint_choice:
                    # Two individually valid switches may target the same sole
                    # reserve. Do not ask the LLM to solve an impossible menu.
                    analysis.remember(plan_action)
                    self.bank_spent += time.monotonic() - started
                    self.log("[pokemon] turn: no safe joint menu; retaining the validated legal fallback")
                    return WithReasoning(plan_action, "Playing the available legal combination.")
            payload = {
                "decision": "doubles_turn",
                "board": analysis.board(),
                "time": {"decision_seconds_left": decision_left, "bank_seconds_left": bank_left},
                "slot_0_choices": menus[0],
                "slot_1_choices": menus[1],
                "code_baseline": baseline,
                "answer_format": "Pick one choice id for slot_0 and one for slot_1, copied exactly from the lists.",
            }
            # Only our player-visible observation and cards previously shown in
            # the draft are used; no species-to-potential-opponent-set inference.
            visible = []
            for key in ("active_pokemon", "opponent_active_pokemon", "team"):
                for entry in obs.get(key) or []:
                    if isinstance(entry, dict):
                        known = self.by_species.get(to_id(entry.get("species")), {})
                        visible.append(known)
                        visible.append(entry)
            legal_moves = [option.get("move_id") for slot in template["slots"]
                           for option in slot["options"] if option.get("type") == "move"]
            payload["pokechamp_reference"] = self.knowledge.for_decision(visible, move_ids=legal_moves)

            def build(ans):
                picks = {}
                for i in (0, 1):
                    cid = str(ans.get(f"slot_{i}"))
                    if cid not in menus[i]:
                        raise ValueError(f"slot_{i} must be one of {list(menus[i])}")
                    picks[f"slot_{i}"] = _parse_choice_id(cid)
                    rows = annotated[i] if i < len(annotated) else []
                    row = next((r for r in rows if r["option"] == picks[f"slot_{i}"]["option"]), None)
                    target_row = next((r for r in (row or {}).get("targets", [])
                                       if r.get("target") == picks[f"slot_{i}"]["target"]), {})
                    blocked = (row or {}).get("blocked_reason") or target_row.get("blocked_reason")
                    if blocked and cid != baseline[f"slot_{i}"]:
                        raise ValueError(f"slot_{i} choice {cid} fails here: {blocked}")
                if len(annotated) < 2:
                    picks["slot_1"] = plan["slot_1"]
                return choice.build(picks)

            result, ans = self.brain.ask(kind="doubles_turn", system=SYSTEM, payload=payload,
                                         schema=object_schema({"analysis": {"type": "string"},
                                                               "slot_0": {"type": "string", "enum": list(menus[0])},
                                                               "slot_1": {"type": "string", "enum": list(menus[1])},
                                                               "reasoning_summary": {"type": "string"}}),
                                         build=build, budget=budget)
        else:
            self.log(f"[pokemon] turn: low on time (budget {budget:.1f}s), playing code plan")
        self.bank_spent += time.monotonic() - started
        if result is None:
            analysis.remember(plan_action)
            self.log(f"[pokemon] turn {analysis.turn}: code plan {plan}")
            return WithReasoning(plan_action, "Playing the highest-value line.")
        analysis.remember(result)
        same = result == plan_action
        self.log(f"[pokemon] turn {analysis.turn}: {result['slot_0']} | {result['slot_1']} ({'= code plan' if same else 'model overrode code plan'}) | {ans.get('analysis', '')}")
        return WithReasoning(result, str(ans.get("reasoning_summary") or "")[:200])


ALLY_FRIENDLY_ATTACKS = {"pollenpuff", "beatup"}


def _parse_choice_id(cid: str) -> dict:
    opt, tgt = cid.split(":")
    return {"option": None if opt == "null" else int(opt), "target": None if tgt == "null" else int(tgt)}


def _choice_id(pick: dict) -> str:
    opt, tgt = pick.get("option"), pick.get("target")
    return f"{'null' if opt is None else opt}:{'null' if tgt is None else tgt}"


def _slot_menu(rows: list[dict]) -> dict[str, str]:
    """Every legal (option, target) pair for one slot, described in plain words with the code's estimates."""
    menu: dict[str, str] = {}
    for r in rows:
        if r.get("blocked_reason"):
            continue
        kind = r.get("kind")
        if kind == "switch":
            menu[f"{r['option']}:null"] = (f"SWITCH to {r['switch_to']} ({r.get('hp_pct')}% HP; its best hit on foes "
                                          f"~{r.get('its_best_hit_on_foes_pct')}%, foes' best hit on it ~{r.get('foes_best_hit_on_it_pct')}%)")
            continue
        if kind != "move":
            menu[f"{r['option']}:null"] = kind.upper() if kind else "pass"
            continue
        name = r.get("move")
        base = f"{name} [{r.get('type')}, {r.get('category')}, BP {r.get('base_power')}" + (f", priority +{r['priority']}" if r.get("priority") else "") + "]"
        note = f" NOTE: {r['note']}." if r.get("note") else ""
        by_target = {t.get("target"): t for t in r.get("targets", [])}
        for tgt in r.get("valid_targets") or [None]:
            t = by_target.get(tgt, {})
            if t.get("blocked_reason"):
                continue
            if (isinstance(tgt, int) and tgt < 0 and r.get("category") in ("Physical", "Special")
                    and to_id(name) not in ALLY_FRIENDLY_ATTACKS):
                continue  # also reject empty ally slots, which have no damage annotation
            target_base = base.replace(f"BP {r.get('base_power')}", f"BP {t['base_power']}") if "base_power" in t else base
            if "hits" in t:  # spread move
                parts = [f"{h['is']} ~{h.get('est_damage_pct_of_current_hp', 0)}% of current HP" + (" KO" if h.get("likely_ko") else "")
                         for h in t["hits"]]
                desc = f"{target_base} hits " + "; ".join(parts) if parts else target_base
            elif "est_damage_pct_of_current_hp" in t:
                if str(t.get("is", "")).startswith("YOUR") and to_id(name) not in ALLY_FRIENDLY_ATTACKS:
                    continue  # attacking your own ally is almost never right; keep the menu clean
                desc = (f"{target_base} → {t['is']}: ~{t['est_damage_pct_of_current_hp']}% of its current HP"
                        + (", likely KO" if t.get("likely_ko") else "") + (f", effectiveness x{t['effectiveness']}" if t.get("effectiveness", 1) != 1 else "")
                        + (", may be immune (ability)" if t.get("maybe_immune_by_ability") else ""))
            elif t.get("is"):
                desc = f"{target_base} → {t['is']}"
            else:
                desc = target_base
            risks = list(dict.fromkeys([*r.get("risk_notes", []), *t.get("risk_notes", [])]))
            menu[f"{r['option']}:{'null' if tgt is None else tgt}"] = desc + note + (" Risks: " + "; ".join(risks) if risks else "")
    return menu
