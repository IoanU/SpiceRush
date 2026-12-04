# Rule updates for the competition (on top of docs/GAME_MANUAL.md)

`docs/GAME_MANUAL.md` stays the authority for everything below that it does not override. These rules
were announced on 2026-12-04 and apply to every competition round **from now on**:

| # | Rule | Replaces / narrows in the manual |
|---|---|---|
| R1 | **No ZONE_PARALLEL auction.** Every round uses the SEQUENTIAL auction: one store at a time, each offered once. | "AUCTION": organizers could choose ZONE_PARALLEL |
| R2 | **At most 2 stores per team** (`auctionSettings.maxStoresPerTeam = 2`). | the per-team cap was configurable |

## What this means for the bot

* ZONE_PARALLEL code paths (multi-round batch bidding, close-order reasoning, `must_win_spread`, which
  only acts inside a parallel batch) are dead code at runtime. They stay in the code but must not be
  the reason to prefer one strategy over another.
* With 2 stores max, the portfolio question is only "which 1–2 stores"; scarcity comes from the
  number of teams versus the number of stores on the map, not from a higher per-team cap.
* The bot still reads `auctionSettings` from `GET /game/state` at runtime; nothing is hard-coded.

## What this means for testing (referee and simulator)

* `workflow/scenarios.json` contains only SEQUENTIAL scenarios with `auctionMaxStoresPerTeam: 2`. The old
  `parallel-60` scenario (ZONE_PARALLEL, 3 stores per team) was replaced by `lowdemand-60`: same hidden
  settings (demand per customer 1.2, k 3.5, cancel penalty 10%), SEQUENTIAL, 2 stores.
* Scenarios with 3 stores per team (for example `scarce-50` in `docs/results/referee/`) no longer match the
  competition. Rebuild scarcity with 2 stores per team, either with more teams or with a map that has
  fewer stores.
* Earlier verdicts that included `parallel-60` / `scarce-50` are re-read on the valid scenarios only:
  `team/status/IOAN_REGELE.md`, 2026-12-04 19:04.
