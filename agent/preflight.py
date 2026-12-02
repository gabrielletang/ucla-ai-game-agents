"""Readiness check; --llm makes exactly one small paid model request."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

from dotenv import load_dotenv

from agent.llm import object_schema
from examples.llm.providers import ProviderError, provider_from_env

ROOT = Path(__file__).resolve().parent.parent


def configured(value: str | None) -> bool:
    if not value or not value.strip():
        return False
    return not any(s in value.lower() for s in ("your_key", "placeholder", "replace_me", "..."))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llm", action="store_true", help="Make one small OpenAI request (API usage billed).")
    args = parser.parse_args(argv)
    load_dotenv(ROOT / ".env", override=False)
    ready = True
    print(f"Python {sys.version_info.major}.{sys.version_info.minor}")
    for name in ("OPENAI_API_KEY", "ALTRUAGENT_OFFICIAL_AGENT_KEY"):
        ok = configured(os.getenv(name))
        ready &= ok
        print(f"{'OK' if ok else 'MISSING'} {name}")
    for name, marker in (
        ("pokechamp", "pokechamp/llm_vgc_player.py"),
        ("stackelberg-speaker", "werewolf/src/agents/llm_agent/chatgpt_agent.py"),
    ):
        ok = (ROOT / "vendor" / name / marker).is_file()
        ready &= ok
        print(f"{'OK' if ok else 'MISSING'} source: {name}")
    print("Sources present does not mean the full research agents or LoRA are enabled.")
    if args.llm:
        if not configured(os.getenv("OPENAI_API_KEY")):
            print("SKIP model probe: configure OPENAI_API_KEY first.")
            return 1
        try:
            provider = provider_from_env()
            result = provider.complete_structured(
                [{"role": "user", "content": "Connectivity test only. Return status=ok."}],
                "connection_check",
                object_schema({"status": {"type": "string", "enum": ["ok"]}}),
                timeout=20,
            )
            if result.get("status") != "ok":
                raise ProviderError("unexpected structured result")
            print(f"OK live structured response: {provider.model}")
        except (ProviderError, RuntimeError) as exc:
            print(f"FAILED model probe: {exc}")
            return 1
    if not ready:
        print("Run python -m agent.configure_keys, or git submodule update --init --recursive as needed.")
    return 0 if ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
