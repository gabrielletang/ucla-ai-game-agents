# GPT-6 Sol configuration and verification

On 2026-12-02 (America/Los_Angeles), the shared default model for Pokémon and Werewolf changed to **`gpt-6-sol`**. The exact name is documented in the [OpenAI model catalog](https://developers.openai.com/api/docs/models/gpt-6-sol). The configured account's model listing included this ID; requesting the bare name `gpt-6` returned `model_not_found`.

The existing Chat Completions provider and strict JSON-schema output remain in use. No additional request parameters or model-specific strategy changes were needed. An explicit `OPENAI_MODEL` environment setting overrides the default. Existing installations must update their ignored local `.env` and restart after active games finish; changing the repository template alone does not change an existing runtime.

## Verification

- Full offline suite: **931 passed**, with 80 existing MCP SDK deprecation warnings.
- One real structured-output connectivity request succeeded in **1.05 seconds**.
- Three synthetic game-state checks used real OpenAI responses through the course agents:

| Scenario | Elapsed time | Result |
| --- | --- | --- |
| Pokémon draft | 3.26 seconds | Legal draft selection; one model call, no retry/fallback |
| Pokémon doubles turn | 5.97 seconds | Legal joint action; one model call, no retry/fallback |
| Werewolf seer vote with a known wolf result | 1.62 seconds | Selected the checked wolf; one model call, no retry/fallback |

These are individual compatibility and timing checks, not a latency guarantee or a win-rate evaluation. They did not create platform matches. Earlier game reports retain `gpt-4.1`, the model actually used then.

This switch changes the decision model in our existing agents. It does not implement PokéChamp's original search, reproduce its paper's benchmark, or enable the separately trained Stackelberg Refiner.
