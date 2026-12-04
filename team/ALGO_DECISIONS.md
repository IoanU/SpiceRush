# Algorithm decisions — filled after testing, ticked by the humans

Owner: MATEI (algorithms) + X (engine throughput/latency); both may add rows. WORKFLOW_DECISIONS §15.
Rules: every number comes from held-out maps (never seen in search/training), common random numbers,
≥ 1 000 sim games per row, then the real-server referee for the chosen combo. Latency = median µs per
decision in the C++ build (Release) on the 20-core laptop. Fill sections as results arrive.

Status legend: ⏳ not tested · 🧪 sim only · ✅ referee-accepted · ❌ rejected

## 1. Auction valuation (bid cap per store)
| Algo | What it does | Median score vs champion | Worst decile | Zero-store rate | µs / decision | Status |
|---|---|---|---|---|---|---|
| A0 | Champion (baseline heuristic) | 1.000 | | | | ✅ |
| A1 | Analytic + portfolio overlap + scarcity | | | | | ⏳ |
| A2 | Monte Carlo rollouts with/without the store | | | | | ⏳ |
| A3 | Learned (LightGBM value + P(win)) | | | | | ⏳ |
| A* | Stacked meta-model over A1–A3 | | | | | ⏳ |

Behaviour charts: bid cap vs realized store value; win rate vs price paid; by scarcity ρ.

## 2. Pricing (per store, per tick)
| Algo | What it does | Median score vs champion | Worst decile | Avg rating at end | µs / tick | Status |
|---|---|---|---|---|---|---|
| P1 | Myopic exact (champion, + C001 hold price) | 1.000 | | | | ✅ |
| P2 | Lookahead / MPC with rating dynamics | | | | | ⏳ |
| P3 | RST / PI controller + Kalman/RLS estimators | | | | | ⏳ |
| P* | Stacked meta-model | | | | | ⏳ |

Behaviour charts: price path vs zone average; fill ratio vs target band; rating over time.

## 3. Supply (contracts)
| Algo | What it does | Median score vs champion | Leftover units at end | Stockout ticks | µs / tick | Status |
|---|---|---|---|---|---|---|
| S1 | Pipeline + cancel trick (champion) | 1.000 | | | | ✅ |
| S2 | Horizon LP incl. endgame | | | | | ⏳ |

## 4. Learned models and NNs (prediction quality, held-out maps)
| Model | Target | MAE / R² | µs / call (C++) | vs LightGBM | Verdict |
|---|---|---|---|---|---|
| LightGBM | store profit / next-tick sales | | | — | ⏳ |
| XGBoost | same | | | | ⏳ |
| CfC / LTC (liquid) | next-tick sales / rating | | | | ⏳ |
| LIF SNN (spiking) | final auction price | | | | ⏳ |
| ESN / GRU | same | | | | ⏳ |

## 5. Simulator (X)
| Metric | Value |
|---|---|
| Games / s (20 cores) | |
| Parity vs real server (max per-tick diff) | |
| Games simulated (total) | |

## 6. Recommended combos — tick one
- [ ] **A — Best score:** auction __ · pricing __ · supply __ · models __ → median __ , worst decile __ , __ µs/tick
- [ ] **B — Fastest:** auction __ · pricing __ · supply __ · models __ → median __ , __ µs/tick
- [ ] **C — Balanced (recommended default):** auction __ · pricing __ · supply __ · models __ → median __ , __ µs/tick

Why each combo, in two lines each: _(filled with the results)_
