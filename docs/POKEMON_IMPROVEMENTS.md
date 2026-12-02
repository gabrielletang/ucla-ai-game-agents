# Pokémon improvements after friend matches

Reviewed on 2026-12-01 (America/Los_Angeles). Both matches below used the earlier agent, before these changes.

## Observations

- [First match](https://platform.altruagent-game.com/replay/db40ba20-2aee-4ad5-91c4-8472c9a6d233): loss after four battle turns; our side had 0 Pokémon remaining, the opponent had 3. The opponent's Flutter Mane and Indeedee-F concentrated damage before our slower attacks. Our decision text incorrectly treated double targeting as protection against Protect/redirection. The last-turn Prankster Taunt into grounded Indeedee-F was blocked by Psychic Terrain.
- [Second match](https://platform.altruagent-game.com/replay/cb1bc6e0-2106-451a-a2a7-a8f888327a06): loss after nine battle turns. Early double targeting knocked out Pelipper before Tailwind. Later decisions attempted Fake Out after the first turn on the field, triggering validation retries; a final Wild Charge selected the empty ally position.

These were gameplay weaknesses, not an inability to connect to OpenAI or the competition platform. Raw local logs remain ignored and are not published.

## Changes

- Evaluate possible opposing lead pairs and their worst matchups, including focus fire and Helping Hand, when choosing four Pokémon and two leads. Preserve complementary damage coverage. Expose incoming attacks and effective speed to the model during battle, so it can consider surviving before setting speed control or attacking.
- Add grounded Psychic Terrain/priority checks, known priority-blocking abilities, Dark-type Prankster immunity, and first-turn Fake Out checks to the model's action menus. Remove ordinary attacks aimed at ally positions. Keep a validated fallback for unusual cases where filtered menus have no jointly legal solution.
- Explain Protect and Follow Me correctly. Treat an opponent's possible defensive move as a risk, not a certainty or a reason to remove a legal attack. Keep tactically legal low-scoring choices, such as consecutive Protect, available to the model.
- Correct damage estimates for Normal-type conversion abilities such as Pixilate, grounded terrain boosts and weight-based moves such as Heavy Slam. Include known weather speed abilities and visible Protosynthesis/Quark Drive boosts in speed estimates.
- Preserve move history through mandatory replacement phases, and explain that passing the unaffected slot during replacement is required rather than a lost battle turn.

The mechanics were checked against the primary Pokémon Showdown implementations of [moves](https://github.com/smogon/pokemon-showdown/blob/master/data/moves.ts), [abilities](https://github.com/smogon/pokemon-showdown/blob/master/data/abilities.ts), and [battle actions](https://github.com/smogon/pokemon-showdown/blob/master/sim/battle-actions.ts).

## Validation and limits

- Full offline suite: **931 passed**, with 80 existing MCP SDK deprecation warnings. Tests isolate credentials and block external network calls.
- One real OpenAI `gpt-4.1` response on a synthetic late-game Psychic Terrain fixture: valid response in 3.5 seconds, no retry or fallback; the menu excluded blocked Prankster Taunt and the model selected Protect plus the empty slot's required pass. This checks integration and filtering, not whether Protect was the optimal move. The fixture is not an exact replay reconstruction.
- Code review and whitespace checks passed. A staged-content scan checked for configured secret values before publication.

The damage and lineup code remains a heuristic, not a full Pokémon Showdown simulator or the original PokéChamp search. Opponent attacks are possible scenarios, not predictions. No rematch with the updated version has yet established a win-rate improvement.
