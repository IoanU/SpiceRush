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
| Pricing | P2 MPC with rating dynamics (M3c) | 1.000 / 1.001 vs P1 | neutral (default constants) |
| Pricing | P2 with 5× rating sensitivity, scale known | 1.004 / 1.035 | pays only if strong + known |
| Pricing | P3 RLS + RST fill controller (M3d), best variant | 1.000 / 0.989 vs P1 | neutral / slightly worse |
| Pricing | P3 with supply sized for its own price | 0.914 / 0.918 | worse (loop through supply) |
| Cash | liquidity-trap rescue `cash_shrink_qty` (B-liquidity) | 1.004 / 1.012 (mean 1.12 / 2.65) | candidate for the Python bot; trapped games 12 → 7 / 1200 |
| Supply | S2 margin filter 10 % + endgame front-loading (M3e) | 1.003 / 1.013 (mean 1.06 / 2.84) | small, low-risk |
| **Stack** | **A1 + rescue + S2** | **1.125 / 1.213** vs baseline (mean 1.21 / 3.42) | best so far; p10 0.88 (fails 0.97) |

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

## Open follow-ups

* Learn the rating price-sensitivity online (makes P2 useful if the organizers raise it).
* M7: tune the stack (a1_haircut, s2_min_margin, stock buffer, must-win) on search maps, check held-out.
