# Algorithms report (MATEI) — designs and measured results

Every number is from paired common-random-numbers games in the C++ engine (`bots/learn/compare.py`):
the same map, hidden settings, seed and seats are played with the base and the candidate in the two
subject seats. Fields: **zoo** = six rival-zoo bots (M2), **self** = six baselines. Maps from the X4
generator (every 4th game the Default map), hidden settings from the Monte Carlo prior. Held-out =
game seed % 10 ≥ 7. Ratios are candidate ÷ base per game.

## Summary

| Decision | Algorithm | Held-out median (zoo / self) | Verdict |
|---|---|---|---|
| Auction | A1 analytic + portfolio + scarcity + working capital (M3a) | **1.12 / 1.18** vs baseline | candidate; tails fail the 0.97 bar |
| Auction | A1, haircut 0.35 | **1.18 / 1.33** | tune in M7 |
| Auction | A2 Monte Carlo rollouts (M3b) | 1.157 / 1.405 vs baseline; **0.973 / 1.011 vs tuned A1** | tie with the tuned A1 at ~100× cost |
| Auction | A3 learned (GBDT → C++, M5) | 1.089 / 1.213 vs baseline; 0.99 / 1.00 vs tuned A1 (haircut 0.2) | tie; exact export, 0.8 µs/call |
| Auction | M6 meta-model (LightGBM) over A1–A3 | predicts realized value worse than A1 alone (R² 0.32 vs 0.37) | not built into a policy |
| Pricing | P2 MPC with rating dynamics (M3c) | 1.000 / 1.001 vs P1 | neutral (default constants) |
| Pricing | P2 with 5× rating sensitivity, scale known | 1.004 / 1.035 | pays only if strong + known |
| Pricing | P3 RLS + RST fill controller (M3d), best variant | 1.000 / 0.989 vs P1 | neutral / slightly worse |
| Pricing | P3 with supply sized for its own price | 0.914 / 0.918 | worse (loop through supply) |
| Cash | liquidity-trap rescue `cash_shrink_qty` (B-liquidity) | 1.004 / 1.012 (mean 1.12 / 2.65) | candidate for the Python bot; trapped games 12 → 7 / 1200 |
| Supply | S2 margin filter 10 % + endgame front-loading (M3e) | 1.003 / 1.013 (mean 1.06 / 2.84) | small, low-risk |
| **Stack** | **A1 + rescue + S2** | **1.125 / 1.213** vs baseline (mean 1.21 / 3.42) | p10 0.88 (fails 0.97) |
| **Tuned (M7)** | **stack tuned by the loop + must-win spread** | **1.355 / 1.459** vs baseline on 300 fresh games; p10 0.972 / 0.956; zero-store 0 / −3 | **candidate for the real-server referee** |

Main lesson so far: the money is in **cash and the auction** (overpaying, the liquidity trap), not in
pricing. The baseline's myopic price on the exact demand model is already near-optimal.

## A1 — analytic auction valuation (M3a)

Per zone of the store on sale: our marginal customers with portfolio overlap
`pop·((k+1)/(k+1+o) − k/(k+o))` (k = our stores in the zone, o = expected rival stores: known from
closed rounds, `q = remaining slots / remaining stores` for unsold ones), the store's own pool sets
units (shelf-capped), profit/tick at the myopic optimum × (T − 2) × haircut, and the cap never
reaches into the store's **working capital** (units × unit cost × contract cap). Never-DNQ guard made
batch-aware for ZONE_PARALLEL. Ablation: without the working-capital cap the median gain drops from
1.12 to 1.03 (zoo).

## P2 — MPC pricing (M3c)

Receding horizon (40 ticks + terminal value), two-level price path (next shopping p0, then steady p),
exact customer split by rating, learned dpc/k, fulfilment and sales-weighted price rating terms; rival
zone-average price inferred from our own rating change (`avg = p / (1 − term/0.05)`); falls back to P1
without a rival, while exploring, with an empty shelf or short cash (liquidity guard).

## P3 — signal-processing / control pricing (M3d)

**Plant.** Per store, sampling period T_s = 1 tick, one tick of transport delay (the price set after
tick t acts at the shopping of t+1). Demand per customer is linear in price:
`y_t = sold_t / C_t = a − b·p_{t−1}` with `a = dpc`, `b = dpc / (k·w)`; the output of interest is the
fill ratio `f_t = sold_t / stock_t`.

**Estimator (Kalman / RLS).** θ = [a, b] with regressor x = [1, −p], recursive least squares with
forgetting λ = 0.97 — equivalent to a Kalman filter whose state is a random walk with process noise
∝ (1/λ − 1)P. Only uncensored ticks update it (stock left over ⇒ sold = willing); sold-out ticks
still feed the controller with f = 1. Residual variance tracked by an EMA (σ²).

**Exploration (Thompson sampling).** Draw θ̃ ~ N(θ̂, σ²P) (Cholesky of P) and price for the draw —
a principled replacement for the baseline's ±6 % alternation. Measured: costs ~3 % median, so off
by default.

**Feedforward.** Profit optimum for θ̃: `p* = (a/b + c)/2`; stock rationing `p_s = (a − stock/C)/b`;
`p_ff = max(p*, p_s)`.

**Feedback (RST vs PI).** Integral action on the fill error, velocity form
`δ_t = δ_{t−1} + K (f_{t−1} − f_ref)`, f_ref = 0.95. Plant gain around the operating point
`g = ∂f/∂p = −b·C/stock`. RST by pole placement for the first-order delayed plant
`f_{t+1} = g·p_t + d` with the integrator `R(q⁻¹) = 1 − q⁻¹`, `S = K`, `T = K`: the closed-loop
characteristic polynomial is `1 − (1 − K|g|) q⁻¹`, so the pole α is placed by `K = (1 − α)/|g|`
(α = 0.5 by default: half the error removed per tick, no overshoot). The PI baseline uses a fixed K.
**Anti-windup:** δ clamped to ±15 % of p_ff (conditional integration by saturation), and the final
price clamped to [c + 1, R − 1].

**Result.** Best variant (RST, no Thompson, supply sized like the baseline) is neutral against P1
(1.000 / 0.989 median, worse tails); RST beats PI by ~1 %; sizing supply for P3's own price closes a
second loop (price → supply → fill → price) and loses 8–9 %. P1 optimises on the server's exact
demand model (rounding, per-zone split), so an approximate linear estimator plus feedback cannot beat
it — the controller only adds lag.

## Liquidity trap (B-liquidity)

A team that enters PLAYING cash-poor keeps the order quantity and shortens the contract until it fits
its cash: d = 2 is one delivery for two paid ticks = 2 × list ≈ the sale price, so profit is ~0 and the
cash never recovers (game 354: 150 ticks at ~5 k). `cash_shrink_qty` keeps the longest affordable
duration and shrinks the quantity: with cash X, units delivered = X(d − 1)/(p·d) grows with d.

## S2 — supply plan (M3e)

S1 (the baseline pipeline) pays 1.30 × the cheapest list price per unit sold (median; p90 2.0 ×), an
overhead of 13 % of revenue (21 % in short games): supplier premium +8.3 % (capacity competition),
7.6 % of spend on 2-tick and 10.8 % on 3–4-tick contracts, 528 stuck-queue cancels / 60 games.
**Why no LP:** every contract wastes exactly one paid tick (deliveries t+2 … t+d), so for a fixed
number of contracts their alignment does not change the cost — an interval-covering LP adds no
decision at this granularity. What is recoverable is (a) deliveries that cost more than they sell for
(margin filter: skip if offer × d/(d − 1), cancel-trick adjusted, > price × (1 − margin)) and (b) the
end-of-game tail (front-loading: when the longest contract placed now cannot reach the end, buy the
uncovered ticks' sales now — leftovers keep the min list price, short contracts cost 1.5–2 × list).

## M7 — self-improvement loop

`bots/learn/improve.py` with the fixed contract `team/goal.json`: Optuna TPE (90 trials) → CMA-ES (60),
200 paired search games per field per trial, held-out check every 25 trials, keep-bar
0.1 × 0.05·√ln N in ratio units, overfitting stop after 3 widening search–check gaps (not triggered:
gap 0.10 → 0.14 → flat). Incumbent (trial 60): `{"a1_haircut": 0.193, "a1_wc_cycles": 0.477, "s2_min_margin": -0.047, "stock_buffer_frac": 0.3, "must_win_cap_frac": 0.591, "must_win_rounds_left": 6, "reserve_cash": 36474, "cash_shrink_qty": true, "s2_frontload": true, "must_win_spread": true}`.
Search median 1.426, held-out 1.367. The held-out check exposed +2 zero-store games: all in
ZONE_PARALLEL with one store per team against a baseline field, where every team ranks the open
rounds alike and collides on the same store → `must_win_spread` (bid the escalated cap on every
open round of the final batch; rounds close one by one and a team at its limit is skipped) → −6.
Confirmed on 300 fresh seeds (≥ 5000). What the loop learned: **bid much less** (haircut 0.19),
**keep more reserve** (36 k), **stock more** (buffer 0.30), escalate earlier (6 rounds).
Caveat: the sim auction is a cap model (winner pays second cap + 1); the live sniping dynamics and
real opponents must confirm it (real-server referee).

## A2 — Monte Carlo auction valuation (M3b)

K = 8 paired engine rollouts per store (`spice::run_game` inside the policy): ownership of closed rounds
as observed, unsold stores to random rivals with probability q (scarcity), hidden settings incl. game
length from the Monte Carlo prior, all teams the baseline with learning off, CRN between the with /
without arms; value = 30 % quantile of the profit-per-tick gain × (T − 2) × haircut, then A1's
working-capital cap. Its gain over the untuned A1 (+12 % / +10 %) is its lower bids; against the tuned
A1 it ties (0.97 / 1.01) with worse tails, at ~100× the cost: rollouts over the prior cannot know more
than the analytic value (M4: value is mostly hidden settings + luck).

## M4 — GBDT surrogates (LightGBM default, XGBoost cross-check)

6 000 engine games (generated maps 4–12 players + Default map, sampled hidden settings, random lineups of
our policies and the zoo); split by map seed (30 % held out). Features = what a bot sees at decision time.

| Target | Held-out R² | Note |
|---|---|---|
| store profit, observable features | 0.03 (strong owners) / 0.045 (all) | XGBoost agrees (R² between models 0.78) |
| + game length | 0.59 | game length is the dominant unknown at auction time |
| + all hidden settings (oracle) | 0.75 | the rest is competition + luck |
| **profit per tick**, observable | **0.25**, well calibrated | → A3 = this × the bot's planned T |
| clearing-price quantiles q10/q50/q90 | coverage 0.12 / 0.50 / 0.86 | → P(win \| bid) |
| next-tick sales, LightGBM | 0.94 | the exact formula with learned dpc/k: 0.99999 → keep the formula |

Top profit features: total population, supply per population, population per store, average supplier
price, auction order, zone population.

## M6 — stacking

1 200 games with two `valuation_probe` seats (play the tuned A1; record the raw A1 / A2 / A3 value of every
store they bid on), 4 724 stores the probes won, target = realized profit per tick; 1 436 held-out stores
(split by game seed). Single signals calibrated by a 1-D linear fit; meta = LightGBM.

| Signal | R² | Spearman |
|---|---|---|
| **A1 analytic** | **0.37** | **0.57** |
| A2 Monte Carlo mean / 30 % quantile | 0.27 / 0.10 | 0.50 / 0.35 |
| A3 learned (GBDT) | 0.29 | 0.52 |
| meta: all signals / + context | 0.32 / 0.31 | 0.56 / 0.55 |
| context features only | 0.25 | 0.51 |

A1 is the best predictor in every scarcity band; the meta-model only adds variance (the other signals
carry no information A1 lacks). With M3b/M5 (A2, A3 tie the tuned A1 in games): the valuation is not
the bottleneck — the bid level is, and the remaining variance is hidden settings + luck (M4).

## M8 — neural arm

See `docs/research/NN_RESULTS.md`: next-tick sales from 8 ticks of history — CfC best learned model (MAE 2.26 vs
LightGBM 2.42), GRU/MLP tie, LIF SNN and ESN worse; the exact formula the bot uses is 60× better. No adoption.

## Open follow-ups

* Learn the rating price-sensitivity online (makes P2 useful if the organizers raise it).
* M7: tune the stack (a1_haircut, s2_min_margin, stock buffer, must-win) on search maps, check held-out.

## Addendum 2026-12-05 — long-game discount: field dependence and a guard (MATEI item 3)
The 5-credit long-game discount (A-disc) is a rating purchase through the zone relative-price term. It pays
when neighbouring stores price like ours (A/baseline clones: x1.06-1.08 in 20-team fields) and loses next to
zoo-style extremes (8 teams zoo x0.979, X's /api/compare field x0.986) or once a store is near the 5.0 rating
ceiling. Guard params (C++, default off): `disc_max_rating` 4.5 + `disc_min_rivals` 2 -> never significantly
worse than A in any field, PASSes `learn.gates` wherever active (fresh seeds, 800 paired games per field).
Details, table and figure: `docs/results/discount-fields/README.md`. Related live finding: rating death spiral
next to an undercutter (`docs/results/linux-check/README.md`).
