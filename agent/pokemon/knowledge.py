"""Bounded reference facts from the pinned PokéChamp source checkout.

This is a partial knowledge-module integration, not PokéChamp's player or
minimax implementation. No upstream Python (or ML dependencies) is imported.
Only moves, abilities and items actually supplied by the caller are looked up;
species do not cause us to infer unrevealed sets or hidden information.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Callable, Iterable


DEFAULT_ROOT = Path(__file__).resolve().parents[2] / "vendor" / "pokechamp"
FILES = {
    "moves": "moves/moves_effect.json",
    "abilities": "abilities/ability_effect.json",
    "items": "items/item_effect.json",
}
MAX_EFFECT_CHARS = 280
MAX_REFERENCE_CHARS = 6_000
LIMITS = {"moves": 20, "abilities": 10, "items": 10}


def _identifier(value: object) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower()) if isinstance(value, str) else ""


class PokeChampKnowledge:
    """Load reference JSON once per match, tolerating missing submodules/data."""

    def __init__(self, root: str | Path | None = None, *, enabled: bool | None = None,
                 log: Callable[[str], None] = print):
        self.root = Path(root or os.environ.get("POKECHAMP_ROOT") or DEFAULT_ROOT)
        enabled = os.environ.get("POKECHAMP_KNOWLEDGE", "1") != "0" if enabled is None else enabled
        self._tables: dict[str, dict[str, str]] = {}
        self.issues: list[str] = []
        if not enabled:
            self.status = "disabled"
            return
        for kind, filename in FILES.items():
            try:
                raw = json.loads((self.root / "poke_env/data/static" / filename).read_text(encoding="utf-8"))
                if not isinstance(raw, dict) or not raw:
                    raise ValueError("expected a non-empty JSON object")
                table = {}
                malformed = 0
                for key, entry in raw.items():
                    effect = entry if isinstance(entry, str) else entry.get("effect") if isinstance(entry, dict) else None
                    ident = _identifier(key)
                    if not ident or not isinstance(effect, str):
                        malformed += 1
                        continue
                    if not effect.strip():  # upstream leaves some ordinary moves undescribed
                        continue
                    table[ident] = " ".join(effect.split())[:MAX_EFFECT_CHARS]
                if not table:
                    raise ValueError("no usable effect descriptions")
                self._tables[kind] = table
                if malformed:
                    self.issues.append(f"{kind}: ignored {malformed} invalid entries")
            except (OSError, UnicodeError, ValueError) as exc:
                # Do not echo arbitrary file contents or environment values.
                self.issues.append(f"{kind}: unavailable ({type(exc).__name__})")
        self.status = "unavailable" if not self._tables else "partial" if self.issues else "ready"
        if self.issues:
            log("[pokemon] PokéChamp knowledge " + self.status + ": " + "; ".join(self.issues)
                + ". Existing analysis and LLM decisions remain available; check the pinned vendor submodule and JSON data.")

    def for_decision(self, entries: Iterable[dict] = (), *, move_ids: Iterable[str] = ()) -> dict:
        """Return a small fact sheet for the provided, player-visible sets.

        `move_ids` (typically current legal moves) have priority over reserves.
        No input dict is copied wholesale, and opponent sets are never looked up
        by species. Descriptions can be approximate/outdated; game options win.
        """
        names: dict[str, list[str]] = {kind: [] for kind in FILES}

        def add(kind: str, value: object) -> None:
            ident = _identifier(value)
            if ident and ident not in names[kind]:
                names[kind].append(ident)

        for move in move_ids:
            add("moves", move)
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            moves = entry.get("moves") or []
            if isinstance(moves, (list, tuple, dict)):
                for move in moves:
                    add("moves", move if isinstance(move, str) else move.get("id", move.get("move_id"))
                        if isinstance(move, dict) else None)
            add("abilities", entry.get("ability"))
            add("items", entry.get("item"))

        result: dict = {
            "source": "sethkarten/pokechamp (pinned vendor submodule)",
            "scope": "Move/ability/item reference only; not the upstream VGC player or minimax search.",
            "status": self.status,
            "guidance": "Reference descriptions may simplify mechanics. Current server state and legal actions take precedence. "
                        "An entry explains a known option; it does not reveal an opponent's unobserved set.",
        }
        if self.issues:
            result["issues"] = list(self.issues)
        result.update({kind: {} for kind in FILES})
        for kind in FILES:
            selected: dict[str, str] = result[kind]
            table = self._tables.get(kind, {})
            for ident in names[kind]:
                if ident not in table or len(selected) >= LIMITS[kind]:
                    continue
                selected[ident] = table[ident]
                if len(json.dumps(result, ensure_ascii=False)) > MAX_REFERENCE_CHARS:
                    del selected[ident]
        return result
