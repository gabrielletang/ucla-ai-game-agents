# First integration validation

Tested on 2026-12-01 (America/Los_Angeles), using Python 3.12 and OpenAI `gpt-4.1`. Gameplay revision: `775e972f3e288524ba3d95f9037e0192ddb39989`.

## Setup and automated checks

- OpenAI: one real structured-output connectivity request succeeded.
- AltruAgent: Official Agent Key accepted; agent authentication and assignment discovery succeeded.
- Offline test suite: **884 passed**. Tests isolate real credentials and block external network calls. The 80 deprecation warnings concern the MCP SDK's legacy `streamablehttp_client` name.
- Both upstream Git submodules were present at the pinned revisions in `THIRD_PARTY_NOTICES.md`.
- `.env` was excluded from Git; staged contents were checked against locally configured secret values before publication.

## Completed platform games

| Game | Setup and result | Successful LLM responses | Latency min / median / max |
| --- | --- | --- | --- |
| [Pokémon VGC Doubles Draft replay](https://platform.altruagent-game.com/replay/3079d9c2-ecc7-4d47-81d4-df71cdab0440) | Two independent self-hosted seats using this agent; normal completion, player 2 won. Draft, lineup, moves and replacement switches exercised. | 27 | 1.3 / 1.8 / 3.0 seconds |
| [Werewolf replay](https://platform.altruagent-game.com/replay/3c8738fd-aea7-4dd0-b265-b46e174bb897) | One self-hosted seat against six platform Reference Easy players. Our seat was a wolf and won; normal completion. Public speech, wolf private chat, day votes and night kills exercised. | 16 | 1.2 / 2.1 / 7.8 seconds |

The local runtime log recorded **0 fallback events, 0 invalid-answer events, 0 decision-code errors and 0 out-of-time events** across these two games. Latencies are the runtime's rounded request timings, not an independent benchmark. The runtime was stopped after both games finished.

## What this establishes

The two course agents can authenticate, receive assignments, use real model responses, submit actions and complete games. Pokémon reference descriptions were enabled; the trained Stackelberg Refiner was **off**. These games do not validate a seer's investigation path, every possible battle mechanic, the optional Refiner deployment, paper-result reproduction, or a statistically meaningful win rate. Pokémon self-play does not measure strength against another implementation; one Easy Werewolf win is only an integration result.

A logging issue observed during the run was corrected afterward: newly spawned agents now use the starter's flushed `print_line` logger, so decision messages appear promptly instead of waiting in a subprocess output buffer. This does not change decisions. Raw local game logs remain ignored under `logs/`.
