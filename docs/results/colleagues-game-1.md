# Friendly game vs colleagues' server (2026-12-05 17:00, 20 teams, 24 stores, 150 ticks)

Our bot: matei champion (`workflow/champion.json` as is). Result: rank 9 / 20, score 279 141 (profit 179k);
top 3: 418k / 412k / 361k; 3 teams DNQ. Flight record: `runs/live-colleagues/bot-479548-*.jsonl` (local).

* Score tracked the stores' customer potential, not price or rating: revenue/tick 3.4k (us, ~152 customers
  over 2 single-zone stores) vs 6.1k (top two, ~250 customers incl. a two-zone store). All ratings ended
  3.33-3.57 (150 ticks), our median price 38, supply fine (queue wait 1 tick, 4-5 empty-shelf ticks).
* Our auction valuation ranked all 6 two-zone stores LAST (caps 17-28k vs 40-51k single-zone); the winners
  bought them for 24-29k. Teams that paid 45-49k for single-zone stores finished 16th-17th.
* Cause: A1's cap = min(value, cash - reserve - working capital), and the working capital grows with the
  store's sales volume x contract cap. The champion assumed 500 ticks (contract cap 50) on a 150-tick game
  (cap 15): working capital ~3.3x too large, and the better the store the lower its cap.

Changes (branch matei): `a1_wc_flat` (A1 param, default off) = working capital of an average store of the map,
so every cash-clamped store gets the same cap; `workflow/candidates/champion_colleagues.json` = champion +
`playing_ticks` 150, `a1_wc_flat`, `a1_wc_cycles` 0.15 for the colleagues' server.
