# UCLA AI Game Agents

Two course agents for **Pokémon VGC doubles** and **seven-player Werewolf**, using OpenAI for decisions and the AltruAgent self-hosted runtime. One process routes each assigned game to its own player implementation.

## What is implemented

| Component | Current behavior |
| --- | --- |
| Pokémon agent | Computes draft, team-preview and battle candidates; an LLM chooses the action; validates choices and falls back on timeout or invalid output. |
| PokéChamp integration | Reads move, ability and item descriptions from the pinned upstream source and supplies a bounded reference to the LLM. **This is a partial knowledge integration, not PokéChamp's original VGC player or minimax search.** |
| Werewolf agent | Tracks public evidence and role-specific private information; an LLM makes votes, night actions and utterances. |
| Stackelberg Speaker integration | Optional client for a separately served trained Werewolf Refiner. Reads the original prompt from the pinned source and refines public speech only. **Off by default; the OpenAI baseline is not the trained Refiner.** |

Both upstream repositories are included as **Git submodules** at fixed commits. Use a recursive clone to download their complete source. Attribution and license details: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Install

Requires Python 3.11+ and Git.

```bash
git clone --recurse-submodules https://github.com/gabrielletang/ucla-ai-game-agents.git
cd ucla-ai-game-agents
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m agent.configure_keys
```

The configuration command privately prompts for two keys and saves them to the ignored local `.env`. Empty input preserves an existing value.

- `OPENAI_API_KEY`: your OpenAI API key. Both game agents default to **GPT-6 Sol**: `OPENAI_MODEL=gpt-6-sol`.
- `ALTRUAGENT_OFFICIAL_AGENT_KEY`: the Official Agent Key from the platform **Agent Configuration** page.
- On that page, set the public repository to `https://github.com/gabrielletang/ucla-ai-game-agents`.

No additional “agent API” service is required for the baseline. Do not put keys in `.command` scripts, source files or GitHub. `.env.example` contains blank placeholders only.

The exact API model ID is [`gpt-6-sol`](https://developers.openai.com/api/docs/models/gpt-6-sol), not `gpt-6`. For an existing installation, set `OPENAI_MODEL=gpt-6-sol` in your local `.env`, then restart the runtime after any active games finish. Pulling this repository or rerunning key setup does not overwrite an existing `.env`. This changes the model used by both game agents; it does not enable PokéChamp's original search or the optional trained Werewolf Refiner. Earlier validation records retain the model actually used in those runs.

For an existing checkout, download pinned sources with `git submodule update --init --recursive`. On macOS, the Chinese `.command` launchers provide installation, key configuration and game modes; the Chinese guide is [使用说明.md](使用说明.md).

## Verify and play

```bash
# Offline tests: credentials and external network access are isolated.
python -m pytest -q

# Local readiness check; does not call an LLM.
python -m agent.preflight

# Optional: one small paid LLM connectivity request.
python -m agent.preflight --llm

# Authenticate with the platform; does not create or play a match.
python -m agent --check-tournament

# Run for matches created on the platform Testing page.
python -m agent --match

# Run for registered tournament games.
python -m agent --tournament

# Or handle both kinds with one process.
python -m agent --tournament --match
```

Waiting for assignments uses **no AI tokens**. Active game decisions call the LLM and incur API usage. Start with a single test game and inspect decision latency and fallback logs. Keep the process and computer awake while playing; stop with Ctrl+C. Do not start duplicate runtimes for the same seats.

## Optional experiments

- Pokémon ablation: set `POKECHAMP_KNOWLEDGE=0` to compare the same agent without upstream reference descriptions. Missing source data is explicitly reported and the baseline remains available.
- Stackelberg Refiner: separately deploy **Qwen2.5-7B-Instruct with the upstream Werewolf LoRA adapter**, expose a compatible `/chat/completions` endpoint, and set the `STACKELBERG_REFINER_*` variables shown in `.env.example`. A generic model endpoint alone is not that trained adapter. This integration is a course variant: it supplies public state and public speech, withholds the true private role, and leaves votes/night actions unchanged. Failed refinement retains the base draft. Deployment and paper-result reproduction are not part of the default installation.

Tests validate interfaces, action handling and isolation; they do not establish a win rate or reproduce either paper's benchmark. Rules and runtime protocol are described in [GAMES.md](GAMES.md); the original starter documentation is preserved in [docs/STARTER_README.md](docs/STARTER_README.md).

The first two real platform games, API checks and measured response times are recorded in [docs/VALIDATION.md](docs/VALIDATION.md).
