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

## 7. C — liquidity (playing-side params only: identical auctions; 600 pairs per cash level, then confirmation)

| variant | start cash 100k | 60k | 40k | verdict |
|---|---|---|---|---|
| `stock_buffer_frac` 0.40 (vs 0.30) | -0.8 % mean, EV -31k | -0.7 % | -0.5 % | reject |
| **`stock_buffer_frac` 0.20 / 0.10 / 0.05 / 0** | EV +26k / +44k / **+52k** / +55k (fresh seeds, 1 800 pairs; better in 64-73 %, p10 0.983-0.985) | +30k (0.20) | +8k / +11k (0.20 / 0.15) | **adopted 0.05** |
| no `cash_shrink_qty` | median +2.2 % but mean -1.4 %, p10 0.91 | mean -2.4 %, p10 0.86 | p10 0.94 | keep the rescue (tail) |
| `cash_buffer` 8k / 0 | -0.7 % / neutral | -0.2 % / neutral | -0.15 % / neutral | keep 2k |
| `s2_frontload` off | neutral | neutral | neutral | keep |
| rating guard off (ablation) | EV -6.6k | -9.1k | -15k | the guard matters more when cash is short |

Buffer 0.05 robustness: 250 ticks +1.9 % mean (EV +31k), 1000 ticks +1.2 % (EV +85k), value bidder +1.1 % (EV +43k).
Reason: the 30 % buffer tied cash (contracts are prepaid) and left unsold stock at the end; short stock is already
covered by the rating guard and `cash_shrink_qty`.

## 8. Bidding layer added today (ablations, full games incl. the auction, cap regime)

| ablation of the champion | effect | |
|---|---|---|
| `first_pick_top` 0 (no customer-potential first pick) | **-20 %** (EV -724k) | first pick is one of the most valuable pieces |
| `second_fallback_ratio` 0 | **+6.7 % mean**, +0.9 % median (EV +224k, fresh 1 800 pairs) | on 40 stores / 20 teams "remaining <= 1.5 x free slots" is always true, so the 2nd-store selection never applied (`select_top_mult` 0 gave identical games) |
| ratio 0 + `second_fallback_rounds` 4 | **+8.5 % mean, +3.7 % median, EV +264k**, better in 63 %, p10 0.92; 250 ticks +9.2 %, 1000 ticks +9.1 %; start cash 40k neutral | **adopted** |
| ratio 0 + `select_top_mult` 1 / 3 | +6.0 % / +6.8 % | 1.5 kept |
| `opportunistic_cap` 0 | neutral (EV +14k [-15k, +49k]) | kept (live: uncontested stores) |
| `reserve_cash` 25k / 50k | neutral, noisy (p10 0.78-0.82) | unchanged |
| value bidder without the ratio | neutral (its selection is wide anyway) | |

Not testable in the sim: the live last-second shot, jump and final floors (cap regime = ascending outcome).

## 9. Combined result and the best bot

| comparison (T ~ 500 unless stated, held-out seeds) | zoo | self | mix |
|---|---|---|---|
| new champion vs champion before today's evening changes | median 1.082, mean 1.127 | 1.032 / 1.070 | 1.076 / 1.117 |
| same at 250 / 1000 ticks (median) | 1.088 / 1.098 | 1.037 / 1.033 | 1.095 / 1.093 |
| new champion vs value bidder (Ioan, as pushed) | 0.989 / 1.013 | 0.934 / 0.958 | 0.997 / 0.999 |
| value bidder + today's playing changes vs value bidder as pushed | 1.016 / 1.023, p10 0.978 | 1.012 / 1.022 | 1.015 / 1.022 |
| **value bidder + today's changes vs new champion** | **1.027 / 1.068**, p10 0.76 | **1.104 / 1.110**, p10 0.83 | **1.029 / 1.084**, p10 0.78 |

* The playing-side gains (guard, buffer) transfer to the value bidder (+2.2 % mean).
* The value bidder (value-relative caps, Ioan) with today's playing changes is the strongest bot in the sim (+3-10 %
  median, +7-11 % mean vs the new champion) but with a heavier tail (p10 0.76-0.83). The champion config is NOT switched
  to it: that is the humans' call (tail risk vs mean, worst-round ranking).

## 10. Expected value summary (per game, final shape, ~3.4M mean score)

| change | adopted in the matei champion | EV / game | median | evidence |
|---|---|---|---|---|
| second-store selection active (ratio off, fallback 4) | yes (461de83) | +264k [+235k, +291k] | +3.7 % | 1 800 fresh pairs + 250/1000 |
| stock buffer 0.30 -> 0.05 | yes (9878e39) | +52k [+46k, +59k] | +0.9 % | 1 800 fresh pairs + 250/1000, low cash, 2 bases |
| rating guard | yes (6ffac8b) | +7k-15k (+0.2-0.6 %) | 0 | 1 800 fresh pairs, spirals -84 % |
| disc 10 / disc 15 / Amazon / ration cap / volume | no | negative | | sections 3-4 |
| switch to the value bidder (+ today's changes) | no (humans) | ~+8 % mean | +3-10 % | 1 800 pairs, p10 0.76-0.83 |
