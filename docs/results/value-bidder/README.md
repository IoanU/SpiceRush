# Value bidder (2026-12-05): a cap that follows the store's value — candidate, not the champion

Measured in the **ascending** auction model (mentors, afternoon of 2026-12-05): the sim's cap auction, where the
winner pays the runner-up's cap + 1, is the right model of a well-played live round
(`docs/results/bidding/BENCHMARK.md` section 5). An earlier one-shot version of this work was dropped: it was
measured with first-price single bids, which no longer apply.

**Why.** Simulation-dashboard game 4 (`final20-s1`, 20 bots): the final score followed the customer potential of a
team's two stores (correlation 0.95), so the auction decided the game. The three Champions finished 13th-15th:
they paid 13-16k for average first stores, skipped the two-zone stores (selection: "better ones are still to
come"), which went to others at ~2.5k, and ended with the leftovers. Their PLAYING per unit of potential was
among the best. In the ascending field below the current champion ends with ONE store in ~69 % of its seats.

**Candidate `workflow/candidates/value_bidder.json`** = champion params + two keys:

| Param | Rule |
|---|---|
| `cap_rel_gamma` 3 (new, default off) | a wanted store's cap = spendable x min(1, V / V_best)^3, V = rank value, V_best = best not-yet-auctioned store: we climb far for the best stores left and little for weak ones |
| `select_top_mult` 6 (existing) | wider selection for the 2nd store; the 1st store stays as the champion's (never-DNQ guard) |

**Results** (paired: two Champion seats played once as the champion, once as the candidate; same map, settings,
seed; generated 40-store maps, sampled settings, T = 500):

`field_asc.py` — a game-4-like field: 3 Champions, 6 baselines, 3 zoo aggressive, 8 bid-model seats (M1-M4):

| Variant (stage 1, 200 games) | median | p10 | better | 1-store seats |
|---|---|---|---|---|
| value cap gamma 1 / 2 / 3 | 1.45 / 1.59 / 1.59 | 0.98 / 1.01 / 1.00 | 87-91 % | 277 -> 211 / 148 / 128 |
| **gamma 3 + select_top_mult 6** | **1.85** | **1.17** | **98 %** | 277 -> 49 |
| + first store selective | 1.99 | 1.24 | 97 % | 277 -> 54 |
| select_top_mult 6 alone (no value cap) | 1.00 | 1.00 | 41 % | 277 -> 236 |
| first store selective alone | 1.20 | **0.63** | 64 % | **30 zero-store seats** |

| Confirmation (fresh seeds 1.1M+, 600 games) | median [95 % CI] | p10 | better | notes |
|---|---|---|---|---|
| **gamma 3 + sel 6 (adopted)** | **1.787 [1.739, 1.910]** | 1.128 | 94 % | rank 12.6 -> 6.8, paid/seat 30.8k -> 16.2k |
| + first store selective | 1.886 [1.792, 1.961] | 1.176 | 95 % | |
| 9 rival seats also run it: gamma 3 + sel 6 | 1.225 [1.202, 1.265] | 0.756 | 73 % | 0 zero-store seats |
| 9 rival seats also run it: + first selective | 1.106 | **0.631** | 60 % | **8 zero-store seats** -> not adopted |

Standard `compare` fields (cap regime, seeds 1.2M+, 400 games/field, 2 000 games):
**median 1.646 [1.615, 1.682]**, mean 1.816, p10 1.061, better in 94 %, no extra zero-store games;
zoo 1.78, self 1.60, mix 1.58, smart9 1.74, smart18 1.31 (held-out medians).

Not done: real-server games. The gain is large mostly because the current champion often ends with one store in
these fields; the size of the gain live depends on how the other teams bid.

Script (run from `bots/`): `field_asc.py experiments.json [games] [start]` — paired runs in the game-4-like field;
`copies` = rival seats running the candidate.
