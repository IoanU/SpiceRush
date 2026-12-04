# Algorithm decisions — filled after testing, ticked by the humans

Owner: MATEI (algorithms) + X (engine throughput/latency); both may add rows. WORKFLOW_DECISIONS §15.
Filled by MATEI on 2026-12-04 from the sim results in `docs/results/` (details and designs:
`docs/research/ALGOS_REPORT.md`, `docs/research/NN_RESULTS.md`).

**How the numbers were made.** Paired common-random-numbers games in the C++ engine
(`bots/learn/compare.py`): the same map, hidden settings, seed and seats are played with the champion and
with the candidate in two subject seats; fields = rival zoo (6 zoo bots) and a baseline field (6 baselines);
maps from the Las Vegas generator (every 4th the Default map), hidden settings from the Monte Carlo prior.
Score = per-game ratio candidate ÷ champion, **held-out games only** (game seed % 10 ≥ 7, never used in
tuning), reported as *zoo / baseline field*. Rows have 300–600 games per field (90–180 held-out per field;
the template asked ≥ 1 000 — the combo rows use 300 fresh seeds plus the held-out runs). The champion here is
the C++ port of the Python champion (bit-identical decisions, M1). **Auction regime:** the sim auction lets
every team bid up to its cap ("max-bid"); live bots snipe at the deadline (~2 credits per store when
uncontested), emulated by the `sniper` wrapper (validated: +2.7 % sim vs +3.0 % live). Both are shown where
they differ. Latency = median / p99 µs per decision, C++ Release (-O3), this machine (12 cores), measured
by a timer wrapper over 30 eight-team Default-map games.

Status legend: ⏳ not tested · 🧪 sim only · ✅ referee-accepted · ❌ rejected

## 1. Auction valuation (bid cap per store)
| Algo | What it does | Median score vs champion | Worst decile | Zero-store games (cand − champ) | µs / decision | Status |
|---|---|---|---|---|---|---|
| A0 | Champion (baseline heuristic) | 1.000 | — | — | 1.4 / 4.8 | ✅ |
| A1 | Analytic + portfolio overlap + scarcity + working-capital cap | 1.12 / 1.18 (max-bid) | 0.83 / 0.87 | 0 / 0 | 1.5 / 5.1 | 🧪 |
| A1 tuned (M7) | A1, haircut 0.19, reserve 36 k (+ the supply/guard rows below) | **1.355 / 1.459** max-bid · 1.005 / 1.009 snipers · 1.012 mixed | 0.972 / 0.956 | 0 / −3 | 1.5 / 5.1 | 🧪 candidate |
| A2 | Monte Carlo: 8 paired engine rollouts with/without the store | 1.16 / 1.41; **0.97 / 1.01 vs tuned A1** | 0.83 / 0.96 | 0 / −2 | **32 765** / 49 879 | 🧪 tie, 20 000× slower |
| A3 | Learned: exported LightGBM profit/tick × planned T | 1.09 / 1.21; **0.99 / 1.00 vs tuned A1** | 0.77 / 0.86 | 0 / −1 | 4.3 / 18.7 | 🧪 tie |
| A* | Stacked LightGBM over A1–A3 | predicts realized value worse than A1 alone (R² 0.32 vs 0.37) | — | — | — | ❌ not built |

Behaviour (`docs/results/M9/behaviour.png`, `M6/stack.png`): realized profit rises steadily with A1's value
but the spread is wide (store value is mostly hidden settings + luck: M4). A1 is the best predictor in every
scarcity band. What moves the score is the **bid level**, not valuation accuracy.

## 2. Pricing (per store, per tick)
| Algo | What it does | Median score vs champion | Worst decile | Avg rating at end | µs / tick | Status |
|---|---|---|---|---|---|---|
| P1 | Myopic exact (champion) | 1.000 | — | not measured | 4.8 / 58 | ✅ |
| P2 | MPC 40-tick lookahead with rating dynamics | 1.000 / 1.001; 1.004 / 1.035 if ratings 5× more price-sensitive *and* known | 0.976 / 0.968 | not measured | 69 / 166 | 🧪 neutral |
| P3 | RLS/Kalman + Thompson + RST fill-ratio controller | 1.000 / 0.989 (best variant) | 0.931 / 0.916 | not measured | 4.8 / 59 | 🧪 neutral/worse |
| P* | Stacked meta-model | not built (P2/P3 neutral) | — | — | — | ❌ |

Behaviour: P2 periodically undercuts the zone to build rating; P1 and P3 track each other. P1 optimises on
the server's exact demand formula with online-learned dpc/k; nothing beats it under the default constants.

## 3. Supply (contracts)
| Algo | What it does | Median score vs champion | Leftover units at end | Stockout ticks | µs / tick | Status |
|---|---|---|---|---|---|---|
| S1 | Pipeline + cancel trick (champion) | 1.000 | not measured | not measured | 4.8 / 58 | ✅ |
| Rescue | `cash_shrink_qty`: when cash binds, long contracts with fewer units | 1.004 / 1.012 (mean 1.12 / 2.65) | — | trapped games 12 → 7 / 1 200 | same | 🧪 |
| S2 | Delivered-unit margin filter + endgame front-loading (no LP: alignment is cost-neutral) | 1.003 / 1.013 (mean 1.06 / 2.84) | ~0 by design | — | same | 🧪 |

S1 pays 1.30 × the cheapest list price per unit sold (13 % of revenue). Behaviour: S2 builds ~290 units on the
shelf before the end instead of buying 2-tick contracts at 2 × list.

## 4. Learned models and NNs (prediction quality, held-out maps)
| Model | Target | MAE / R² | µs / call | vs LightGBM | Verdict |
|---|---|---|---|---|---|
| LightGBM | store profit/tick (auction time) · price q50/q90 · next-tick sales | R² 0.30 · coverage 0.50 / 0.90 · R² 0.94 (no history) | **0.79** (C++ export) | — | used in A3 |
| XGBoost | store profit · next-tick sales | R² agrees with LightGBM (0.78 between models) · 0.93 | — | ≈ | cross-check only |
| CfC (liquid, ncps) | next-tick sales from 8 ticks | MAE **2.26** / R² 0.996 | 945 (Python) | −6 % MAE | ❌ (exact formula: MAE 0.039) |
| LIF SNN (snntorch) | next-tick sales from 8 ticks | MAE 3.39 / R² 0.992 | 1 133 (Python) | +40 % | ❌ (bid-train task needs live logs) |
| ESN / GRU / MLP | next-tick sales from 8 ticks | 6.24 / 2.45 / 2.52 | 215 / 213 / 36 | +158 % / +1 % / +4 % | ❌ |

Exact demand formula with the true settings: MAE 0.039 — the bot already uses it with online-learned dpc/k.

## 5. Simulator (X)
| Metric | Value |
|---|---|
| Games / s | X: 8.5–9 k/s native, fixed policies (1 thread); MATEI: baseline ×8 ≈ 165/s per core incl. learners; **X3 batch runner (`spicesim batch`): final-like 500 ticks × 20 teams × ~40 stores 2.9 games/s on 1 thread → 33.8 on 20 (×11.8); 50-tick Default 92 → 832 games/s** |
| Generator (Las Vegas) / settings (Monte Carlo) | 0 rejected maps in 12 000 (2–40 players, re-checked after R3); hidden settings incl. game length 30–600 sampled per game |
| Parity vs real server | MATEI: C++ policy = Python champion on 36 k sim decisions + 531 auction calls / 98 ticks live (0 mismatches); **engine vs Java server (X5): 2 recorded live games (40 + 60 ticks, py + cpp seats, auction_a1 incl.), 48/48 auction rounds, 392/392 team-ticks (cash/score/revenue) and 784/784 store-ticks (rating/stock) identical, max score diff 0** (re-run by X). Shuffling only queue ties + auction order: 6/156 team-ticks match, final scores move up to 24 % → supplier-queue position matters |
| Games simulated (MATEI, total) | ≈ 60 k (tuning, comparisons, 6 000 + 1 200 dataset games) |

## 6. Recommended combos — tick one

All three keep **P1 pricing**, the online learners and the never-DNQ guard (batch-aware + spread).

- [x] **A — Best score (recommended):** ✅ chosen by the team 2026-12-04, champion switched (`workflow/champion.json`, runtime cpp) — auction **A1 tuned** · pricing **P1** · supply **S1 + rescue + S2** ·
      models: none at runtime → median **1.355 / 1.459** (max-bid) · 1.005 / 1.009 (snipers) · 1.012 (mixed);
      worst decile 0.972 / 0.956; zero-store 0 / −3; **1.5 µs / bid, 4.9 µs / tick** (p99 59).
      Params: `auction_a1` + `docs/results/M7/m7a_confirm.json`.
- [ ] **B — Fastest:** combo A with the online learners off (`learn: false`) → median 1.147 / 1.299,
      worst decile 0.70 / 0.84; **1.4 µs / bid, 3.8 µs / tick (p99 5)**.
- [ ] **C — Balanced / lowest risk:** auction **A0 (champion)** · pricing **P1** · supply **S1 + rescue + S2**
      (+ stock buffer 0.30, guard 6 rounds / 0.59, batch-aware, spread) → median 1.048 / 1.083 (max-bid) ·
      1.003 / 1.009 (snipers) · 1.007 (mixed); worst decile **0.978 / 0.977** (passes the 0.97 bar);
      zero-store 0 / −2; 1.4 µs / bid, 4.8 µs / tick. Params: "safe" in `docs/results/M7/robust_regimes.json`.

Why each combo:
* **A** gains the most wherever rivals bid up to their value and is never worse than C or the champion
  under sniping or a mix (`M7/robust_regimes.png`); confirmed on 300 fresh seeds. Risk: the "bid much less"
  lesson comes from the sim's max-bid auction — the referee should run one scarce field (3 stores/team).
* **B** only matters if the decision time were binding — it is not (tick ≥ 500 000 µs): it saves ~55 µs at
  p99 and costs ~15 % median and a much worse worst decile. Listed because §15.2 asks for it; not advised.
* **C** is the smallest change to the champion (no new auction logic), the only combo whose worst decile
  passes the referee bar in the sim, and it does not depend on how rivals bid. Choose it if the team wants
  the safest step first, then A after the referee has seen a scarce field.

**Real-server referee (2026-12-04, Ioan's league, local Java server, 4 scenarios × 4 games incl. a scarce
field of 8 teams × 3 stores): A ✅ ACCEPT +12.4 % (1.068 / 1.087 / 1.241 / 1.100) · C ✅ ACCEPT +10.6 %
(1.041 / 1.171 / 1.119 / 1.093); no errors, no zero-store games, no C++ deaths (32 C++ seat-games). A and C
differ by less than the referee's noise (±11 % per scenario at 4 games). Reports: `docs/results/referee/`.**

Earlier referee status (real server, Ioan's league): `cpp:baseline` (= champion logic) rejected −2.44 % with two
"silent C++ deaths at tick 1" on the evaluator machine — **not reproduced** on Linux (3 games of the same
scenarios, 6 C++ seats, 0 errors). Fix or explain that before any C++ combo goes to the referee.
