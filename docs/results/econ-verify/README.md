# Verification of the economic audit + experiments A-D (MATEI, 2026-12-05 evening)

Scope: `docs/research/ECONOMIC_AUDIT.md` checked against the code and measured in the engine (final shape: 20
seats, 40-store generated maps, length sampled 450-550 unless stated; paired common-random-numbers games via
`learn.compare`, regime `cap` = ascending-auction outcome). Economic params do not change bid caps, so the
auction (stores won, prices paid) is **identical in both arms** of every pair. Scripts: `diag.py`, `screen.py`
(run from `bots/`); raw summaries `diag_*.json`, `screen_*.json`. Champion = `workflow/champion.json` on matei
(unchanged by this work).

## 1. Audit claims: confirmed / corrected

| Audit claim | Verdict |
|---|---|
| Supply is sized for the uncapped `ideal` price while the store prices with the discount ("potentially flawed" #2) | **Wrong.** `ideal = choose_price(pools, 0, capped=false, ...)` already applies the discount (`disc_gate_` is set per store before both calls). The set price differs from `ideal` only through the fill guard (applies to the capped price only -> supply sized for slightly *more* units), rationing (price above `ideal`; supply sized for `ideal` = restocking, correct) and the first 6 exploration ticks. Measured: stock below willing demand in 2.2 % of store-ticks, fill < 0.8 in 0.46 % -> no material sizing problem. |
| Demand is "exact one tick ahead" | **Qualified.** The *formula* reproduces the server (rounding, rating split, shared shelf; X5 parity). The *prediction* is exact only with exact dpc/k (learned online; wrong early and in sell-out stores until `est_censored_lb`), with every owned store's rating (zone-stats: yes) and with the stock that actually arrives (queued activation and overflow are not predicted). |
| Rival zone average inferable from our rating change (P2) | **Partly.** `pricing_mpc.cpp` already skips clamped ratings (0.5 / 5.0), ticks without stock left (fill must be 1), stores without a selling rival and misaligned ticks; but it assumes the default coefficients (0.05 / 0.02 / 0.8), which are unknown in the final, and a multi-zone store sees only a sales-weighted mix of its zones. The new guard (below) uses only the *sign* of the rating drift with stock on the shelf, no coefficients. |
| Amazon table (x1.15-1.72) | **Analytic only**, relative profit, unlimited cash/shelf/supply, fixed-price rivals. Measured on final score (below): deeper discounts **lose**. |
| Rating spiral (live 2.96 -> 0.5 with stock) | **Confirmed as a real but rare tail**, measured below. |

## 2. Diagnostics A and D (champion, 600 games = 2 383 champion stores)

| metric | champion | champion + rating guard |
|---|---|---|
| stores in a spiral (rating ends <= 1.5 with stock left in >= 70 % of ticks) | **1.59 %** (zoo 2.6 %, mix 2.0 %, self 0.1 %) | **0.25 %** (zoo 0.4 %, mix 0.4 %, self 0) |
| profit/tick of a spiral store vs the median store | 777 vs 2 826 (~ -1M over a game) | 718 vs 2 814 |
| store-ticks where the rating fell with stock on the shelf | 4.8 % | 3.1 % |
| store-ticks with stock below willing demand | 2.2 % | 2.6 % |
| median price / median final rating | 40 / 5.0 | 40 / 5.0 |

D: supply is not the bottleneck mid-game (cash accumulates as profit); the supply formula is left unchanged.

## 3. Screening (200 pairs/field, seeds 200 000+; median / mean of the paired score ratio vs the champion)

| variant | median [95 % CI] | mean | p10 | verdict |
|---|---|---|---|---|
| rating guard (`rating_guard_step` 1, max 8, window 5) | 1.0000 | +0.56 % | 0.994 | confirm |
| guard + `supply_at_set_price` | 1.0000 | +0.50 % | 0.993 | no extra value |
| `ration_cap_frac` 0.05 | 0.979 [0.975, 0.981] | -2.4 % | 0.924 | **reject** |
| volume (all three) | 0.980 [0.976, 0.983] | -2.1 % | 0.924 | **reject** |
| `price_discount_long` 10 | 1.0095 [1.005, 1.012] | -0.26 % | 0.915 | confirm |
| `price_discount_long` 15 | 0.980 | -5.7 % | 0.770 | **reject** |
| Amazon 10, stop at rating 4.0 | 0.997 | -0.8 % | 0.938 | neutral |
| Amazon 15, stop at rating 4.0 / 4.5 | 0.975 / 0.980 | -4.9 / -5.7 % | 0.84 / 0.77 | **reject** |

## 4. Confirmation (fresh seeds 300 000+)

| base, length | variant | pairs | median [95 % CI] | mean | p10 | by field (zoo / self / mix) |
|---|---|---|---|---|---|---|
| champion, 450-550 | guard | 1 800 | 1.0000 [1.000, 1.000] | +0.22 % | 0.993 | 1.000 / 1.000 / 1.000 |
| champion, 450-550 | disc 10 | 1 800 | 1.0031 [1.001, 1.006] | -0.81 % | 0.909 | 0.986 / 1.022 / 1.001 |
| value bidder, 450-550 | guard | 1 800 | 1.0000 | +0.13 % | 0.991 | 1.000 / 1.000 / 1.000 |
| value bidder, 450-550 | disc 10 | 1 800 | 1.0054 [1.003, 1.008] | -0.42 % | 0.909 | 0.991 / 1.027 / 1.005 |
| champion, 250 | guard | 900 | 1.0000 | +0.04 % | 0.994 | |
| champion, 250 | disc 10 | 900 | 0.968 [0.962, 0.972] | -5.4 % | 0.842 | |
| champion, 1000 | guard | 900 | 1.0000 | +0.58 % | 0.990 | |
| champion, 1000 | disc 10 | 900 | 1.0011 [0.998, 1.003] | -0.06 % | 0.937 | |

No variant changed the zero-store count.

## 5. Conclusions

* **Rating guard: adopt-worthy as a tail protection, small in the mean.** It removes ~84 % of the spirals (the live
  failure), never moves the median (it fires rarely), mean +0.1 to +0.6 % on both the champion and the value bidder at
  250-1000 ticks; p10 0.990-0.994 (it costs ~1 % in a minority of games). Worth enabling; it does not change any auction.
* **Discount 10: do not adopt generally.** It helps only against like-priced rivals (self +2.2 to +2.7 %), loses against
  zoo-type fields and in short games (250: -3.2 % median, -5.4 % mean), mean negative at 500. The guarded 5 stays.
* **Amazon (deep discount, stop rule): rejected.** 15 credits costs ~5 % mean with p10 0.77-0.84 at the final shape.
  The analytic table did not survive measurement: rivals' ratings also climb to the 5.0 ceiling within the game, so the
  share advantage is temporary while the margin loss is not.
* **Ration cap / volume package: rejected** (-2 %): rationing a short shelf by price is right in the sim; capping it
  sells out and lowers fulfilment. The colleagues' cheaper pricing is not reproduced as a gain here.
* **Supply sizing: no change** (no material shortage or surplus measured).

## 6. Not done / limits

* C (liquidity after expensive auctions, `cash_shrink_qty`, reserve, contract length, buffer) was **not re-measured**;
  only observed that mid-game cash is not binding.
* Real-server confirmation was **not run**: the guard's effect (+0.2 % mean) is far below what 8 local real-server
  games can resolve; the engine is decision-exact with the server (X5), so the sim numbers carry over for these
  playing-side params, but the live auction timing is not part of these tests.
* Fields are compare's zoo / self / mix; the colleague-emulation field (separate fork) did not finish.
