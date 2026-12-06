# Economic strategy audit — The Spice Rush (MATEI, 2026-12-05)

Scope: supply, demand, pricing, supplier contracts, inventory, endgame and competitor adaptation (the
auction is out of scope). Nothing was implemented for this report. Every claim is marked:

* **[V]** verified in code, in the server implementation, or by a recorded experiment (commit / file cited);
* **[A]** analytic computation done for this report (formulas from `docs/GAME_MANUAL.md`, not the engine);
* **[H]** hypothesis / recommendation, not measured.

Validity of old numbers: experiments before 2026-12-04 19:04 (session 1: M3c/M3d/M3e, liquidity rescue) used the
**old prior** (8 teams, mostly 50-tick games, 40 % ZONE_PARALLEL). They are direction only for the final
(20 teams, 40 stores, ~500 ticks). Experiments from LOOP/LOOP2-4 (X), `docs/results/discount-fields` (MATEI)
and `docs/results/playing-research` §1-3 (Ioan) ran on final-like sim settings and are valid for the
**playing** side (their auction outcome was identical across paired arms or irrelevant). All **bidding**
results before the ascending-auction clarification are invalid (`docs/results/bidding/README.md` banner).

---

## 1. Mechanics: manual vs server implementation

Checked `game-server/.../service/SimulationEngine.java` (`tick`, `processDelivery`, `processSupplierQueue`,
`expireContracts`, `simulateShopping`, `allocateStock`, `updateRatings`) against `docs/GAME_MANUAL.md`.

| Mechanic | Server code | Matches manual |
|---|---|---|
| Tick order: deliver → expire queued → activate (price desc) → expire active → shop → re-rate → score | `tick()` l.127-160 | **[V]** yes |
| Customers `round(pop × r / Σr)` over owned participating stores, Java `Math.round` (half-up) | `simulateShopping` | **[V]** yes |
| `maxDemand = round(customers × dpc)`, `willing = round(max × max(0, 1 − p / (k × avg list price)))` | same | **[V]** yes; R uses the **average listed** price of all suppliers (static) |
| Shared shelf across zones: allocate available stock proportionally to capped demand, largest remainders, ties low zone id | `allocateStock` | **[V]** yes; total sold = min(Σ willing, stock) exactly |
| Fulfilment term on willing demand; price term per zone, sales-weighted average, only if ≥ 2 stores **sold** | `updateRatings`, `computeZoneAveragePrices` | **[V]** yes; a zone where only we sell gives no price term |
| Queue: price-desc, must fit entirely in remaining capacity, no displacement of ACTIVE; expires at `endTick` without refund | `processSupplierQueue` | **[V]** yes; capacity freed by expiry is available only next tick |
| Delivery capped by shelf space, overflow discarded | `processDelivery` | **[V]** yes |
| Net worth = cash + inventory × **cheapest list price** + live contracts' cancellation value | `GameService` | **[V]** per manual; engine port bit-exact (X5, `7fd4715`: 784/784 store-ticks) |

Two consequences the prompt's formulas miss:

1. **Every contract wastes ≥ 1 paid tick [V].** A contract submitted after tick t activates at the earliest in
   tick t+1 and delivers from t+2 to `endTick = t + D`: at most D − 1 deliveries for D paid ticks, even
   with zero queueing. Our cost model already includes it (`unit_cost_multiplier`, `pol_econ.hpp`).
2. **The price term needs a second seller in the zone [V].** In a zone where we are the only store that sells,
   pricing has no rating effect at all; loss-leading there is pure loss.

---

## 2. What the bot does today (champion, `workflow/champion.json`, `engine/policies/baseline.cpp`)

**Demand (A).** `my_customers()` reproduces the server's split **exactly** (same member order, Java rounding,
current ratings from `zone-stats`), `demand_pool = round(customers × dpĉ)`, `willing()` per zone with the
server's rounding, shared shelf as min(Σ willing, stock) [V]. Unknown settings dpc and k are learned online by
`DemandEstimator` (`estimate.hpp`, grid search on own sales, censored ticks handled), with
`est_censored_lb` (Ioan, `f3272d9`) fixing the 12 % of games where every tick sold out and the estimate stayed
at the prior [V]. Ratings are taken as fixed for the next tick (exact for t+1, since the price set after tick t
acts on tick t+1 with the ratings just broadcast) [V]. No forecast beyond one tick.
→ The prompt's "deterministic demand forecasting" is **already implemented and exact one tick ahead**; the
residual uncertainty is dpc/k (learned in the first ticks) and **future ratings** (ours and rivals').

**Pricing (B).** `choose_price()` enumerates every integer price 1..R and maximises
`(p − unit_value) × min(willing(p), stock_next)` [V]. This *is* joint price/inventory clearing with the exact
rounding, multi-zone pools and current stock: it returns max((V+c)/2, clearing price) automatically, and better
than the closed form (discrete prices, rounding, per-zone pools). `unit_value` = replacement cost
(cheapest list price × waste/cancel-trick multiplier); on the **final tick** it is the cheapest list price, which
is exactly the net-worth value of a leftover unit [V]. On top:
* `price_discount_long` 5 when T ≥ 250 (X, `6757f11`/`cb79d74`), gated by `disc_max_rating` 4.5 and
  `disc_min_rivals` 2 (MATEI, `a4b458a`/`c817b04`) and `disc_fill_guard` 1.0 (Ioan, `f3272d9`) — a bounded,
  state-dependent **rating purchase**;
* `hold_price_until_stock` (C001, `7db9c79`): unsellable price while the shelf is empty (avoids the
  stockout penalty on willing demand);
* `explore_ticks` ±6 % alternation for the first 6 ticks (estimator identification).

**Supply (C).** `on_tick` → per store target = sales at the uncapped myopic price + `stock_buffer_frac` 0.30 −
carry-over, covered at t+2; `plan_supply()` orders from the cheapest (list + learned premium) supplier with free
ACTIVE capacity, duration = min(cap, T − t), `cash_shrink_qty` (longest affordable duration, shrink quantity),
`s2_frontload` (endgame tail); queued contracts stuck 2 ticks are cancelled and that supplier's premium +1 (max 3);
the **cancel trick** (cancel an ACTIVE contract one tick before its end when 2 × (1 − penalty) > D/(D−1)) [V].

**Endgame (H in the prompt).** Final-tick unit value = cheapest list price [V]; no contract extends past T
(contracts past T would score at 80 % refund) [V]; `s2_frontload` [V]; cancel trick off in the last 3 ticks [V];
`discount_off_last` exists but tested neutral (LOOP3, 5/15/40 → 0.993/1.017/1.001) [V].

---

## 3. Timeline of economic strategies (git)

| When | Commit | Change | Evidence |
|---|---|---|---|
| 12-04 12:22 | `7db9c79` | C001 `hold_price_until_stock` | +4.9 % referee (50-tick Python era) [V]; LOOP2 validate 1.023, adopted |
| 12-04 13:31 | `5038df8` | X1 engine core (shop, ratings, contracts, scoring) | parity tests; X5 `7fd4715` real-server parity [V] |
| 12-04 14:12 | `79783e6` | M1 C++ port of the Python baseline + learners | bit-exact parity [V] |
| 12-04 15:01 | `f42a699` | **P2 MPC pricing** (40-tick horizon, rating dynamics, zone-average inferred from own rating change) | 1.000 / 1.001 vs P1; 1.004 / 1.035 only with 5× rating sensitivity and known scale [V, old prior] |
| 12-04 15:13 | `5d31fd6` | **P3 RLS/Kalman + RST/PI fill controller + Thompson** | 1.000 / 0.989; 0.914 when it sizes its own supply [V, old prior] |
| 12-04 15:15 | `ab36a06` | `cash_shrink_qty` liquidity rescue | trapped games 12 → 7 / 1200, median 1.004 [V, old prior]; kept |
| 12-04 15:19 | `d5e8ca9` | S2 margin filter + endgame front-loading (LP rejected: no decision at this granularity) | 1.003 / 1.013 [V, old prior]; frontload kept (LOOP H7e keep), margin filter off (tuner −0.047; Ioan: 0/0.10 → 1.000) |
| 12-04 15:51 | `39d5bdc` | M4 GBDT surrogates; M8 NN demand models | exact formula 60× better than any learned model [V] |
| 12-04 19:17 | `6757f11` | `price_discount_long` (horizon-aware discount) | LOOP H6f/H6g: 4 best then; LOOP2: 5 from 250 ticks, stack 1.049 [V] |
| 12-04 19:29 | `ae10192` | LOOP: 27 hypotheses (buffer, premium, min qty, explore, cancel trick off, frontload off, cash buffer, reserve) | only premium 6 accepted (H5b +2.7 %), later dropped; all else reject [V] |
| 12-04 20:21 | `cb79d74` | `discount_off_last` | LOOP3 neutral [V] |
| 12-04 21:18 | `62e5649` | `price_discount_long_frac` (discount as % of price) | LOOP4 frac 10/12.5/15 % → 0.978/0.995/0.979 (reject) [V] |
| 12-05 10:34-40 | `a4b458a`, `c817b04` | discount guards `disc_max_rating`, `disc_min_rivals`; discount field study | discount helps vs like-priced rivals (×1.06-1.08), hurts vs extreme pricers (×0.98); guard ×1.000-1.079, never harmful [V] |
| 12-05 09:42 | `fec9388`, `1fa5a42` | X17 estimator speed (bit-identical), `est_warm` | neutral, default off [V] |
| 12-05 13:08 | `f3272d9` | Ioan: `disc_fill_guard`, `est_censored_lb`, new champion | discount+guards+fill guard ×1.063; `est_censored_lb` +2.2 % mean; champion ×1.071 vs combo A (1 800 pairs) [V] |
| live 12-05 10:07 | `docs/results/linux-check` | — | rating death spiral: our store 43 vs undercutter 25 in a shared zone, rating 2.96 → 0.5 with a full shelf (one game) [V, n=1] |

Abandoned and why: P2 and P3 were **correctly implemented** (unit tests, designs in `ALGOS_REPORT.md`) but the
economic idea adds nothing at the default `ratingDeltaScale` 0.05 — P1 already optimises the exact model and
the rating term is small relative to the margin. The S2 margin filter is a no-op in the final shape (margins are
always positive at 500 ticks). Supplier premium 6 helped in one loop and did not survive re-checks.

---

## 4. Candidate strategies (prompt §2) against the repository

### A. Deterministic demand forecasting — **implemented, exact one tick ahead [V]**
Rounding, multi-zone split and tick ordering are reproduced (parity tests, X5). What is not forecast: ratings
after t+1. Since our price is re-optimised every tick, a multi-tick forecast only matters for decisions whose
effect lasts (contracts: 50-tick commitments; rating investments). Yes: beyond t+1, demand forecasting **reduces
to forecasting ratings** (ours: deterministic given our fill and the zone average; rivals': unknown prices).

### B. Joint pricing/inventory — **implemented (better than the closed form) [V]**
The grid search beats `max((V+c)/2, V(1 − Q/A))` because of rounding and per-zone pools. Limitations that are
real: (i) price and supply are optimised **sequentially** (supply sized for the uncapped price `ideal`, P3 showed
that closing the loop the other way costs 8 %); (ii) the opportunity cost `unit_value` is the replacement cost,
correct while restocking is possible, and switches to the terminal value only on the last tick — a smooth
transition over the last contract cycle is not modelled [H, small].

### C. Effective supplier cost — **partially implemented [V]**
`unit_cost_multiplier(d, cancel_after, penalty)` covers the one wasted tick and the cancel trick. Not modelled:
the actual queue delay w (only "stuck ≥ 2 ticks → cancel, premium +1"), rivals' queued demand (hidden unless
`exposeQueuedDemand`), splitting contracts to fit residual capacity. Measured relevance in the final shape
(Ioan `diag_supply.py`, 120 games): premium above list ~0 %, queue wait median 1 tick, overflow 0 %, 1-2
never-activated contracts per game [V]. With 3.6× supply capacity over demand at p* on `final20-s1` [A], the
`b × T/(T − w)` correction is worth ~2 % at most (w = 1 of D = 50).

### D. Adaptive supplier bidding — **minimal version implemented (premium ladder) [V]**; a probabilistic
activation model is **not worth it** in the final shape [V by the diag above]. Exception [H]: a real field may
over-order early (TAC SCM "day-0 rush"); the existing ladder handles it.

### E. Competitor modelling — **one narrow inference implemented in P2 (zone average from our rating change),
otherwise not implemented.** Identifiability [A]: per tick we observe each store's rating (zone-stats) and each
team's revenue (leaderboard). A rival store's rating delta = f(fill) + g(zone avg − its price), one equation, two
unknowns per store; revenue is per team (2 stores) and the rating is clamped at 5.0 (no information at the
ceiling). A particle filter cannot separate price from fill without extra structure. **The one cheap, valuable
inference** is ours: `our Δrating − f(our fill)` = price term → the zone's sales-weighted average price,
exactly what we needed in the live death spiral [H, high value, low cost].

### F. "Amazon strategy" — see §5 (the real-engine evidence covers small discounts only).

### G. Stochastic MPC — **implemented as P2 (deterministic MPC), neutral [V, old prior]**. Speed is not the issue
(engine ~46 final-shape games/s on 8 threads, X17); the model error is: rivals' prices are unobserved and the
rating term is small. Recommend against a full stochastic MPC; a 2-phase rating policy (§5) captures the only
dynamic effect that matters.

### H. Endgame — **implemented [V]** (terminal unit value, no contracts past T, frontload, trick off). Not
implemented: leaderboard-aware risk [H]; final standings sort by worst classification then total score over 3
rounds, so variance reduction matters more than the last % of mean.

---

## 5. The Amazon strategy (loss-leading for market share)

**What was tested in the real engine [V].** Only *shallow, permanent* discounts: 3/5/7 credits (5 best;
3 → 1.044, 7 → 1.065 with worse p10), 10-15 % of price (0.978-0.995, rejected), with guards. Never tested:
**deep discount + switch** (acquire, then monetise), below-cost pricing, rating-target switching beyond
`disc_max_rating` 4.5.

**Why a small discount pays (envelope theorem) [A].** Around the myopic optimum the profit loss of a discount
d is second order, ≈ A·d²/V per tick, while the rating gain is first order, ≈ 0.05·d/avg per tick. So a small
discount is always worth it while the rating has room to grow and rivals price like us; a deep one costs
first-order margin. This is exactly the empirical shape (interior optimum near 5 credits ≈ 12 % of p*).

**Analytic model** (`[A]`, one zone, 4 stores, pop 600, dpc 1.5, V 63, c 20, rivals at p* with full fill,
**unlimited shelf, supply and cash**): profit vs no discount at T = 500:

| discount d | permanent | best switch tick → monetise at p* |
|---|---|---|
| 5 | ×1.14 | ×1.15 (switch 360) |
| 10 | ×1.21 | ×1.26 (switch 370) |
| 15 | ×1.22 | ×1.66 (switch 280) |
| 21.5 (= cost, break-even) | ×0.00 | ×1.70 (switch 140) |
| 30 (below cost) | negative | ×1.72 (switch 70) |

At T = 50 every deep variant loses (≤ ×0.98); at T = 1000 gains shrink because rivals with good fill drift to
5.0 anyway (+0.004/tick) and the ceiling erases the advantage. Rating rises ~0.035/tick at d = 30 (3 → 5 in
~60 ticks).

**Why the model overstates it [A + V].**
1. **Cash, not supply, binds.** Contracts are prepaid for their whole duration: one 50-tick contract of
   250 units/tick at 19 costs 237 500 vs 100 000 starting cash [A]. Acquisition doubles volume (willing at
   p = c is ~2× willing at p*) at zero margin — it needs twice the working capital exactly when cash is
   lowest (after the auction). The liquidity trap is already the #1 measured failure mode (B-liquidity).
2. **Rivals are not passive.** With our own champion as the typical rival, everyone already discounts 5;
   the zone average moves with us. Copies of an Amazon bot would fight a price war at zero margin.
3. **Shelf and fill.** More customers than stock → fulfilment < 0.8 → −0.05 × gap per tick (penalty scale
   2.5× the reward): an under-supplied acquisition phase loses rating instead of gaining it.
4. **The price term needs a competitor that sells in the zone**; zones where we are alone gain nothing.
5. **Monetisation is cheap in the model only because rivals stay at p*.** If rivals discount, our return to p*
   puts us above the zone average and the rating decays at up to 0.05 × gap/tick.

**Verdict [H].** Below-cost loss-leading is not viable early (cash) and not robust (rival response). A
*bounded* acquisition phase is worth testing: discount 10-15 credits, stop on a rating target (already
`disc_max_rating`) **and** a cash guard, monetise at p* afterwards, only in zones with ≥ 2 selling rivals and
only with fill ≥ target. Expected gain over today's champion: a few %, not ×1.7. Relative standing: it lowers
rivals' ratings in shared zones (zero-sum share) and raises ours — it helps rank more than net worth.

---

## 6. Strategy audit (consolidated)

| Strategy | Current status | Git evidence | Experimental evidence | Potential impact | Complexity | Recommendation |
|---|---|---|---|---|---|---|
| Exact one-tick demand (rounding, shared shelf) | **Implemented, validated** | `79783e6`, `7fd4715` | parity 784/784 [V] | — | — | keep |
| Online dpc/k estimator + censored lower bound | **Implemented, validated** | `f3272d9` | +2.2 % mean [V] | — | — | keep |
| Myopic grid pricing (joint price/stock clearing) | **Implemented, validated** | M1 | P2/P3 cannot beat it [V, old prior] | — | — | keep |
| Guarded long-game discount (5) + fill guard | **Implemented, validated** | `6757f11`, `c817b04`, `f3272d9` | ×1.063 vs combo A [V] | done | — | keep |
| hold price until stock | **Validated** | `7db9c79` | LOOP2 1.023 [V] | done | — | keep |
| P2 MPC with rating dynamics | **Tested, abandoned** | `f42a699` | neutral; pays only with 5× rating scale [V, old prior] | low | high | revive only if `ratingDeltaScale` is raised |
| P3 control/estimation pricing | **Tested, abandoned** | `5d31fd6` | neutral / −8 % [V, old prior] | none | high | drop |
| S2 margin filter | **Tested, off** | `d5e8ca9` | 1.000 in final shape [V] | none | — | leave off |
| Endgame frontload | **Validated (keep)** | `d5e8ca9` | LOOP H7e keep [V] | small | — | keep |
| Cancel trick | **Validated** | Python baseline | LOOP H7d off → reject [V] | small | — | keep |
| Liquidity rescue `cash_shrink_qty` | **Validated (old prior)** | `ab36a06` | 12 → 7 trapped / 1200 [V, old prior] | medium in thin-cash games | — | keep; re-measure at 500 ticks |
| Supplier premium ladder | **Implemented** | baseline | premium 6: +2.7 % once, not robust [V] | low | — | keep 3 |
| Probabilistic activation / bandit supplier bids | Not implemented | — | supply not binding (diag) [V] | low | medium | skip |
| Zone-average price inference from own rating | **Partial (P2 only)** | `f42a699` | live death spiral n=1 [V] | **high in hostile zones** | low | **implement as a guard** |
| Rival hidden-state filter (particles) | Not implemented | — | identifiability poor [A] | low | high | skip |
| Deep discount + switch ("Amazon", bounded) | **Not tested** | params exist (`price_discount_long`, `disc_max_rating`, `discount_off_last`) | analytic only [A] | medium (uncertain) | low (grid) | **test** (§7) |
| Below-cost loss-leading | Not tested | — | analytic: cash-infeasible early [A] | negative | — | skip |
| Stochastic MPC | Not implemented (deterministic P2 neutral) | — | — | low | high | skip |
| Rating-scale learner | Not implemented (parked) | — | — | high only if scale ≠ 0.05 | medium | build only if organizers change settings |
| Leaderboard-aware risk in endgame | Not implemented | — | — | small-medium (3-round ranking) | low | consider |

**Potentially flawed implementations [H, to check]:**
1. **No reaction to a negative price term.** P1 keeps its myopic price while the rating falls every tick
   with a full shelf (live spiral, 2.96 → 0.5). The bot has every signal (own rating delta, own fill) but no rule.
2. **Supply sized for the uncapped `ideal` price** while the store prices at the capped/discounted price: with
   the discount on, the buffer partly compensates (0.30), but sizing is not consistent with the price actually
   set.
3. **`unit_value` uses the cheapest list price × multiplier** even when the marginal unit comes from a dearer
   supplier with a premium (cost underestimated by up to ~20 % in congested cases; low impact in final shape).
4. **Discount guards act per store, the fill guard per tick:** a store at rating 4.49 alternates around the
   4.5 threshold (discount on/off), harmless but noisy.

---

## 7. Benchmarking methodology

Tools that already exist [V]: `bots/learn/compare.py` (paired CRN, final shape 20 seats / 40-store maps,
fields zoo/self/mix/smart*), `bots/learn/discount_fields.py` (same-seat paired, rival mixes, per-store deltas),
`learn.gates` (bootstrap CI, sign test, p10, zero-store), `docs/results/playing-research/lab.py`,
`diag_supply.py` / `diag_est.py` (supply and estimator diagnostics), the batch runner (`spice_run_batch`), and
the real-server referee with the paired rule (`arena.evaluate --rule paired`).

**Design.** Same map, ownership, settings and seed per pair; only the subject seats change. Strata:
* game length 250 / 500 / 1000 (organisers: ~500);
* rival mix: like-priced (champion copies), extreme pricers (zoo undercut/premium), passive, aggressive,
  "Amazon" copies (self-play);
* supplier congestion: default maps vs maps with capacity scaled ×0.3 (the only way supply binds);
* population per store and shelf (generated priors), single- vs multi-zone stores (`discount_fields` buckets);
* settings: default and Monte Carlo (dpc, k, penalty, rating scale ×1 and ×5).
At least 600 paired games per stratum, fresh seed blocks for confirmation, gates: median CI above 1, p10 drop
≤ 0.01, zero extra zero-store games.

**Metrics** (engine trace already exposes price, sold, willing, rating per store-tick): final net worth, win
rate, Δ vs the best rival, profit/tick, effective cost per sold unit (spend / units sold), activation delay,
wasted prepaid deliveries (queued-expired + overflow), stockout ticks, fill ratio, rating and share
trajectories, cash locked in queued contracts, runtime per decision.

**Amazon grid** (no code change needed for most cells — the params exist [V]):
`price_discount_long` ∈ {5, 10, 15, 20} × stop rule `disc_max_rating` ∈ {4.0, 4.5, 4.9} ×
`discount_off_last` ∈ {0, 100, 250} (late monetisation) × T ∈ {250, 500, 1000} × rival mix ∈ {like-priced,
zoo, Amazon copies} × supplier capacity ∈ {×1, ×0.3}. New code only for: a cash guard (no deep discount while
cash < k × one contract cycle) and a "switch at tick t" param. Ablations: discount alone / + stop rule /
+ fill guard / + cash guard.

---

## 8. Recommendations (ranked by impact / complexity)

1. **Rating-spiral guard via zone-average inference [H, high/low].** Each tick infer the price term from our
   own rating delta minus the fulfilment term; if it is negative for k ticks with fill ≥ target, we are above
   the zone average: lower the price toward the inferred average (bounded by c), or stop discounting decisions
   that assume like-priced rivals. Cheap, uses only our own data, addresses a failure seen live.
2. **Bounded acquisition grid (§7) [H, medium/low].** Parameters exist; one run decides whether 10-15 credit
   discounts with a rating stop and a cash guard beat the current 5.
3. **Re-measure the liquidity rescue and buffer at 500 ticks with the new auction prices [H].** Ascending
   auctions may now cost 10-80k per store (UI sims today); the cash-binding regime is back and the
   session-1 numbers are from another prior.
4. **Consistent supply sizing** for the price actually set (not `ideal`) when the discount is on [H, small].
5. **Leaderboard-aware endgame** (variance down when ahead, the 3-round ranking uses worst classification
   then total) [H, small].

Not worth pursuing: stochastic MPC (P2 already neutral; model error dominates), rival particle filters
(identifiability), probabilistic supplier activation models and bandits (supply not binding in the final
shape), below-cost loss-leading (cash-infeasible, rival response), learned demand models (exact formula 60×
better).

**Proposed architecture [H].** Keep P1 + estimator as the core; add a thin *rating policy* layer with three
states per store — ACQUIRE (bounded discount while rating < target, fill ≥ 0.8, ≥ 2 selling rivals, cash above a
cycle), HOLD (myopic price), DEFEND (inferred zone average below our price with a falling rating: move toward it
or exit the war) — switching on observed state, not on a fixed tick. No MPC needed: the state machine encodes the
only dynamic effect (rating) that the experiments showed to matter.

**Roadmap.** (1) implement the zone-average inference + DEFEND (½ day, unit tests on the server formulas);
(2) run the Amazon grid with the cash guard (sim, 1 run); (3) re-measure cash rescue/buffer under the
ascending-auction prices; (4) real-server referee for the winner (paired rule, ≥ 8 games/scenario).

## 9. Open questions

* Will the final use `publicStoreVisibility` or `exposeQueuedDemand`? Either changes E and D completely.
* Final settings (dpc, k, rating scale, penalty, initial rating): any change of `ratingDeltaScale` makes the
  rating terms (and P2 / Amazon) much more valuable (analytic: d = 10 → ×2.26 at 5× scale).
* How much cash will teams keep after the ascending auction (store prices observed today 1-90k)?
* Are the opponents' bots like-priced (discount pays) or extreme (discount hurts)? The first round's
  observed zone averages (via our rating) answer this for rounds 2-3.

---

## Errata and measurements (2026-12-05 evening) — see `docs/results/econ-verify/README.md`

* "Potentially flawed #2" (supply sized for an uncapped price that ignores the discount) is **wrong**: `ideal`
  already includes the discount; measured shortages are rare (2.2 % of store-ticks), no supply change needed.
* "Exact one tick ahead" holds for the formula, not the prediction (dpc/k estimates, arriving stock).
* Rating spiral: 1.6 % of champion stores in final-shape sims (-1M profit each); the experimental rating guard
  (`rating_guard_*`, default off) cuts it to 0.25 %, mean score +0.1 to +0.6 %, median unchanged.
* Amazon: measured on final score, discounts of 15 (with or without a rating stop) lose ~5 % (p10 0.77-0.84);
  10 helps only vs like-priced rivals and loses at 250 ticks. The analytic table of section 5 is not confirmed.
