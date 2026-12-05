# PLAYING-side research (2026-12-05): discount fill guard, sell-out estimator fix, what does not pay

Scope: everything except the store auction (bidding untouched). Sim = C++ engine through `bots/learn/compare.py`
(paired common-random-numbers games: same map, settings, seed and seats, only the subject seats change),
final shape (20 seats, 40-store maps, SEQUENTIAL, 2 stores/team), fields `zoo`, `self`, `mix`,
**playing_ticks announced** (`"playing_ticks": "TRUE"` / fixed 500). Scripts: `lab.py` (paired runs + bootstrap CI),
`diag_supply.py` (supply flight-record diagnostics), `diag_est.py` (demand-estimate error vs an oracle).
Run them from `bots/`.

## 1. Adopted (champion 2026-12-05)

T = 500 exactly, fresh seeds 120 000+ / 150 000+, 500 games per field (1 500 pairs), 95 % bootstrap CI.

| Candidate | vs | median [CI] | mean [CI] | p10 | better / worse |
|---|---|---|---|---|---|
| MATEI guarded discount (`price_discount_long` 5, `long_game_ticks` 250, `disc_max_rating` 4.5, `disc_min_rivals` 2) | combo A | 1.061 [1.057, 1.064] | 1.072 [1.067, 1.077] | 0.981 | 82 % / 16 % |
| + `disc_fill_guard` 1.0 | combo A | 1.063 [1.059, 1.067] | 1.075 [1.070, 1.080] | 0.987 | 84 % / 14 % |
| `disc_fill_guard` 1.0 alone | guarded discount | 1.0022 [1.0011, 1.0029] | 1.0048 [1.0022, 1.0074] | 0.968 | 55 % / 41 % |
| `est_censored_lb` | combo A | 1.000 | 1.026 [1.021, 1.033] | 1.000 | 22 % / 10 % |
| `est_censored_lb` | discount + fill guard | 1.000 | 1.022 [1.016, 1.027] | 0.993 | 22 % / 14 % |
| **new champion (all three)** | **combo A**, seeds 200 000+, 1 800 pairs | **1.071 [1.066, 1.075]** | **1.095 [1.088, 1.101]** | 0.990 | **86 % / 13 %**, extra zero-store games 0 |

Not yet done: the real-server referee (`arena.evaluate --rule paired`) for the new champion.

**`disc_fill_guard`** — a store that rations its stock by price (stock < willing demand at the best price) gains no
customers it can serve from a discount; it sells the same units cheaper and its fulfilment can fall below the 0.8
target (rating penalty). The guard shrinks the discount until `stock >= f x willing(discounted price)`.

**`est_censored_lb`** — found with `diag_est.py`: in ~12 % of games the demand estimate stayed at the prior
(dpc 1.5, k 3.0) for all 500 ticks. Those stores sell out every tick (shelf-bound), so every sales observation is
censored and `DemandEstimator::estimate` returned the prior. With demand underestimated the shelf is rationed far
too cheaply; knowing the true settings was worth +50 % on average in those games (up to x3.2). The fix uses the
smallest dpc consistent with every sell-out (a lower bound that rises as the price rises, until a tick leaves stock
and the exact estimator takes over). Remaining mean gap to the oracle: 7.45 % -> 1.4 %.

## 2. Tested, not adopted

| Idea | Result | Why |
|---|---|---|
| S2 margin filter on (`s2_min_margin` 0 / 0.10) | median 1.000 | neutral; the M7 tuner's negative value (= off) is fine |
| stock buffer 0.20 / 0.40 (vs 0.30) | p10 0.93 / 0.95 | 0.30 stays best |
| discount 3 / 7 credits (vs 5) | median 1.044 / 1.065, p10 0.98 / 0.97 | 5 best balance |
| `discount_off_last` 30 | identical | no effect |
| carry-over of learned settings between rounds (`play_dpc`, `play_k`, `play_penalty_pct`, oracle values) | median 1.008, mean 1.044 before the estimator fix | most of it was the stuck-estimator games; params kept (default off) for rounds 2-3 if the organizers keep the settings |

## 2b. MATEI's bidding candidates on top of the new champion — NOT adopted (auction regime: sniper / mixed, first price)

> **INVALID (2026-12-05, afternoon).** These results assume one bid per team and round and/or a first-price
> auction (rivals that never re-bid, `snipe_prob` 1, exact bids). The mentors clarified that the live auction is
> ASCENDING: re-bids are allowed >= 500 ms apart per team and lot, the high bid is public and the leader cannot
> raise. Do not use the numbers below for decisions; see `docs/results/bidding/BENCHMARK.md` section 5.


`lab.py` with `"regime": "sniper"|"mixed"`, override `snipe_prob` 1, fields zoo/self/mix/smart9(/smart18), fresh seeds.
The bidding results in `docs/results/bidding` were measured with **no `playing_ticks`** for either side, so the champion
valued stores at the prior horizon of 50 ticks and bid ~10x too little. On competition day `playingTicks` is announced
(`--playing-ticks`), and the picture changes:

| Candidate vs new champion | T unknown (prior 50) | **T known** |
|---|---|---|
| `workflow/candidates/bidding.json` (value bid + selection, exact bid 1 s before the end) | median 1.415 [1.370, 1.447], better 90 % | **0.948 [0.920, 0.973]**, p10 0.60, better 42 % |
| value bid only | — | 0.915, better 38 % |
| selection 1.5 + guard only | — | 0.945, p10 0.51 |
| jump 1500-3000 only | — | 1.001 |
| **bidding-v1** = selection 1.5 + `select_min_owned` 1 + jump 1500-3000 (seeds 400 000+, 1 500 games/regime) | — | sniper **1.048** [1.025, 1.071], mixed **1.058** [1.033, 1.085]; p10 0.61; by field: zoo/self/mix 1.09-1.15, smart9 1.02-1.09, **smart18 0.81** |

Reading: with the horizon known, the value bid loses; bidding-v1 still has a positive median but a heavy tail
(p10 ~0.6 even vs the zoo) and loses when most rivals also select + jump. With the standings ranked by the worst
of the three rounds first, that tail is a risk the team should weigh.

**Team decision (2026-12-05): bidding-v1 switched on in the champion** (selection + guard + jump; no value bid).
Final check of the committed `champion.json` vs the previous champion (seeds 500 000+, 1 500 games/regime):
sniper median 1.118 [1.102, 1.140], mixed 1.129 [1.108, 1.144], better in 66-67 %, p10 0.72, extra zero-store 0.
Caveat: `smart9`/`smart18` rivals are built from `champion.json` itself, so their strength changes with it —
smart18 measured 0.81 (rivals = previous champion params) and 1.11 (rivals = current params). Against strong
select + jump rivals the outcome is uncertain.

## 3. Supply is not the bottleneck in the final shape (items 9, 10, 18 of the ideas list)

`diag_supply.py`, 120 games, champion seat: premium above list ~0 %, queue wait median 1 tick per game,
shelf overflow 0 %, contracts that never activate ~1-2 per game. A supplier model, capacity denial or a computed
stock buffer have almost nothing to recover. (Stores at 0 stock after every tick are shelf-bound and sell their
whole shelf by design — not a liquidity trap.)
