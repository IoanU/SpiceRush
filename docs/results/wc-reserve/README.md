# Working-capital reserve bug (2026-12-05): the biggest stores were priced out once T = 500 was known

**Found while analysing UI game 5** (`final20-s1`): Store 35, the 6th best store of the map, was valued at only
~14-17k by every A1-based bot. A1 caps a store's value by the cash it keeps to stock it:

    v = min(v, cash - reserve_cash - wc),   wc = a1_wc_cycles x unit cost x units/tick x contract cap

`a1_wc_cycles` 0.477 was tuned by the M7 loop when bots valued stores with the 50-tick prior, so the contract
cap (10 % of T) was 5: wc = 2.4 ticks of the store's supply. Since `playing_ticks` 500 is in the champion, the
cap is 50 and the same parameter reserves 24 ticks. A two-zone store (~200 units/tick at ~20) then reserves
~95k of ~64k spendable: its value is negative and it is not wanted at all (Champion, Value bidder and every
candidate built on the champion params).

**Fix:** new A1 param `a1_wc_ticks` (default -1 = the old formula): the reserve in ticks of supply,
independent of the game length. Champion: `a1_wc_ticks` 2.4 (the tuned meaning); the candidates inherit it.

**Results** (ascending model = sim cap auction, T = 500, fresh seeds, paired):

| Field | Candidate vs base | median [95 % CI] | better | 1-store seats |
|---|---|---|---|---|
| game-4-like (`docs/results/value-bidder/field_asc.py`), 400 games | champion + 2.4 ticks vs champion | 1.493 [1.414, 1.544] | 83 % | 557 -> 347 |
| same | champion + 5 / 10 / 0 ticks | 1.455 / 1.284 / 1.483 | 83 / 76 / 85 % | |
| same | value bidder + 2.4 ticks vs value bidder | 1.209 [1.161, 1.244] | 78 % | 109 -> 56 |
| standard compare fields (zoo/self/mix/smart9/smart18), 1 500 games | champion + 2.4 vs champion | 1.492 [1.466, 1.529] | 88 % | no zero-store |
| same | value bidder + 2.4 vs value bidder | 1.265 [1.241, 1.288] | 80 % | no zero-store |
| game-4-like, 600 games | value bidder + fix vs champion + fix | 1.525 [1.471, 1.583] | 90 % | 493 -> 93 |

Not done: real-server games.
