# Bidding system: store selection + last-second jump bids (MATEI, 2026-12-05)

> **INVALID (2026-12-05, afternoon).** These results assume one bid per team and round and/or a first-price
> auction (rivals that never re-bid, `snipe_prob` 1, exact bids). The mentors clarified that the live auction is
> ASCENDING: re-bids are allowed >= 500 ms apart per team and lot, the high bid is public and the leader cannot
> raise. Do not use the numbers below for decisions; see `docs/results/bidding/BENCHMARK.md` section 5.


## Why
* Live auctions are **first-price ascending** (GAME_MANUAL: the winner pays its accepted bid; every bid must
  beat the visible high). Every bot we run snipes `high + max(1, 2 % of high)` in the last two slots.
* In today's 20-bot real-server match every store sold for **1-5 credits**; our champion lost rounds by one
  credit (`BID_TOO_LOW` at 1 and 2). Contested rounds are a coin flip among the last-second bidders.
* Stores differ hugely: realized store profit in one 20-seat sim game ranged 0.25M-2.5M. The champion (A)
  wants nearly every store, so it ends up with the first two it happens to win, not the best two.

## What (C++, default off)
* `select_top_mult` m (policy, `engine/policies/baseline.*`): want the store on sale only if fewer than
  ceil(free slots x m) not-yet-auctioned stores have a higher `store_value` (A1 valuation; full topology from
  `zones[].storeIds`). `select_min_owned` 1: be selective only once we own a store (never risk DNQ).
* Jump bid (needs X's runtime, see SIGNAL): final shot `min(cap, high + J)` instead of `high + 1`.
  Sim emulation: sniper wrapper param `jump` (bids `min(cap, J)`; live the winner pays its bid, the sim
  charges second + 1 -> with a fixed J = 2,000 the cost error is < 4,000 credits per game, < 0.3 % of a score).

## Results (sim, final-like: 20 seats, 40-store maps, `learn.bidding_grid`, 200 paired games per cell, fresh seed blocks)
Ratio = our two seats' score / the same seats playing champion A (median), extra zero-store = DNQ seats.

| variant vs A | sniper regime zoo / self / mix | rivals select+jump 300 (9 / 18 seats) | rivals = our clones, jump 2000 (9 / 18) | extra DNQ |
|---|---|---|---|---|
| jump only (300) | 1.02 / 1.01 / 1.02 | - | - | 0 |
| selection 1.5 only | 1.35-1.44 / 1.18-1.22 / 1.32-1.40 | 0.05 / 0.03 | - | **+384 / +400** |
| selection 1.5 + jump 2000 | 1.60 / 1.72 / 1.72 | 2.15 / 2.04 | 0.93 / 0.41 | **+85 / +199 (self-play)** |
| **selection 1.5 + jump 2000 + select_min_owned 1** | **1.38 / 1.41 / 1.39** (mixed regime 1.36 / 1.41 / 1.36) | **1.67 / 1.52** | **1.09 / 0.81** | **0 everywhere** |
| selection 1.5 + select_min_owned 1, no jump | 1.22 / - / 1.20 | 0.56 / 0.56 | - | 0 |

Max-bid regime (rivals bid up to their caps): selection + select_min_owned 1 without jump x1.18 / 1.01 / 1.13
(zoo / self / mix); the fixed-J wrapper rows there are an emulation artifact (absolute J, not high + J).

## Reading
1. Choosing WHICH stores is worth far more than anything we tuned on pricing (+20-40 % alone, +40 % with
   jumps), because live auctions are almost free.
2. Selection without winning power is dangerous: against rivals that out-race us it waits, loses the good
   stores and DNQs. The never-DNQ guard must be "take the first store as today" (`select_min_owned` 1);
   an earlier must-win trigger (15 rounds) also removes DNQs but gains less in self-play.
3. A jump bid is what turns selection into stores; it costs ~J per store won (first price), trivial next
   to a store's profit (~1M per game) as long as J is in the low thousands.
4. Worst case seen: every rival is a clone of this exact strategy -> x0.81 vs A, no DNQ.

## Recommended candidate (after X's runtime change)
Champion params + `{"select_top_mult": 1.5, "select_min_owned": 1, "snipe_jump_min": 1500, "snipe_jump_max": 3000}` (random jump per round hides the bidding style; sim: random >= fixed, `random-jump.txt`). Runtime: issues #10-#12.
Before any switch: real-server referee with `arena.evaluate --rule paired`, >= 8 games per scenario.

## Live check (real server, 20 seats, final20-s2, 500 ticks; selection only — the jump needs X's runtime)
2 seats A + `select_top_mult` 1.5 + `select_min_owned` 1 (Alpha, Gamma), 2 seats champion A (Beta, Delta), 12 zoo, 4
baseline. 0 errors in all seats; every seat ended with 2 stores. All 4 seats bid in 17-30 rounds and lost most
last-second +1 races (selection seats won rounds 27+34 and 29+33, A seats 11+17 and 23+25, all for 1-3 credits):
the live auction is a coin flip without a jump bid, exactly the premise of this work. Scores (one game, noise):
selection 2.32M / 1.56M, A 3.59M / 1.61M. `live/select-summary.json`.
