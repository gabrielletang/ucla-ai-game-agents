# Third-party sources and attribution

The repository keeps third-party sources as pinned Git submodules, with their original notices intact. These notices do not grant additional rights to upstream code, data or model weights.

| Source | Pinned revision | Use in this project |
| --- | --- | --- |
| [Seth Karten and contributors — PokéChamp](https://github.com/sethkarten/pokechamp) | `f5c359e166625bc1d2955aeaf9c90188b1243550` | `vendor/pokechamp`; reads move, item and ability reference JSON for the course Pokémon agent. Does not run the original player/search. |
| [CjangCjengh and contributors — Stackelberg Speaker / leader_follower](https://github.com/CjangCjengh/leader_follower) | `f9bdee9a7b556dbfbe8eae7b5bc9dce5de1f3cd3` | `vendor/stackelberg-speaker`; optional independently implemented endpoint client reads the upstream Werewolf refinement prompt. No adapter weights are bundled. |
| [gabrielletang/ucla-agent-game](https://github.com/gabrielletang/ucla-agent-game) | `e0a5cb80ad9e75bcf4b7e240a245a8c4539e5113` | Existing course agents and AltruAgent starter/runtime used as the implementation base. Original documentation is retained in `docs/STARTER_README.md`. |

PokéChamp's `LICENSE` is headed “MIT License” but includes additional attribution requirements and an explicit prohibition covering use/distribution/sublicensing/sale in Japan. It should **not** be described as an unmodified standard MIT license. Consult the complete license in the pinned submodule, including notices for bundled dependencies and data.

The pinned Stackelberg Speaker repository has no top-level license file. Public availability is not a blanket grant to relicense its code or weights. This project retains its upstream source reference and attribution, and does not label it MIT. Consult the authors and individual model/data licenses before redistribution or use beyond their terms.

Pokémon game data already supplied by the course-agent base has separate attribution in `agent/pokemon/data/NOTICE.md`. The source references are for coursework experiments; no benchmark reproduction or endorsement by upstream authors is claimed.
