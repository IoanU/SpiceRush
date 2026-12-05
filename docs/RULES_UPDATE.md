# Rule updates for the competition (on top of docs/GAME_MANUAL.md)

`docs/GAME_MANUAL.md` stays the authority for everything below that it does not override. These rules
were announced on 2026-12-04 and apply to every competition round **from now on**:

| # | Rule | Replaces / narrows in the manual |
|---|---|---|
| R1 | **No ZONE_PARALLEL auction.** Every round uses the SEQUENTIAL auction: one store at a time, each offered once. | "AUCTION": organizers could choose ZONE_PARALLEL |
| R2 | **At most 2 stores per team** (`auctionSettings.maxStoresPerTeam = 2`). | the per-team cap was configurable |
| R3 | **Final day: 20 teams, 40 stores** (exactly 2 stores per team on the map). | team count and map were open |

## What this means for the bot

* ZONE_PARALLEL code paths (multi-round batch bidding, close-order reasoning, `must_win_spread`, which
  only acts inside a parallel batch) are dead code at runtime. They stay in the code but must not be
  the reason to prefer one strategy over another.
* With 2 stores max, the portfolio question is only "which 1–2 stores". With 20 teams × 2 = 40 = the number
  of stores, the map could seat everyone exactly; who ends up with 0, 1 or 2 stores depends on bidding.
* The bot still reads `auctionSettings` from `GET /game/state` at runtime; nothing is hard-coded.

## What this means for testing (referee and simulator)

* Every referee game has 20 seats on a 40-store map (`workflow/maps/final20-s1..s4.zip`, built from the
  engine generator with the organizers' generation.json and storesPerPlayer = 2: `python -m arena.maps`).
  These four files were built on 2026-12-04; since 2026-12-05 the generator draws its parameters per map from
  normal priors around generation.json, so `arena.maps` would now build different maps.
  The local server seeds 8 teams; `Admin.team_keys` creates the other 12 through the admin API.
* The simulator prior (`engine/src/mapgen.cpp` `sample_settings`) plays 20 teams, SEQUENTIAL, 2 stores per
  team and a playing phase of 450–550 ticks ("around 500"); settings the manual does not state are normal priors
  around the server defaults. MATEI's sim scripts generate maps with `stores_per_player: 2`.
* `workflow/scenarios.json` contains only SEQUENTIAL scenarios with `auctionMaxStoresPerTeam: 2`. The old
  `parallel-60` scenario (ZONE_PARALLEL, 3 stores per team) was replaced by `lowdemand-60`: same hidden
  settings (demand per customer 1.2, k 3.5, cancel penalty 10%), SEQUENTIAL, 2 stores.
* Scenarios with 3 stores per team (for example `scarce-50` in `docs/results/referee/`) no longer match the
  competition. Rebuild scarcity with 2 stores per team, either with more teams or with a map that has
  fewer stores.
* All verdicts before R3 were played with 8 teams on the 24-store Default map: they show direction, not
  competition-day numbers. Earlier verdicts that included `parallel-60` / `scarce-50` are re-read on the
  valid scenarios only:
  `team/status/IOAN_REGELE.md`, 2026-12-04 19:04.
