# NN results (M8) — neural arm vs LightGBM

Recorded even when negative (WORKFLOW_DECISIONS 9.3). Code: `bots/nn/bench.py`; data: M4 traced engine
games (`data/m4/ticks.parquet`), split by map seed — 166,312 training / 73,688 held-out windows.

**Task.** Units a store sells at the next shopping, from its last 8 ticks (customers, price, stock,
rating, units sold) plus the next tick's known inputs (customers — exact from public ratings — price, stock).
The history implicitly carries the hidden demand-per-customer and elasticity (M4 without history: R² 0.94).

| Model | MAE (units) | R² | latency per decision (µs, CPU, batch 1) | params |
|---|---|---|---|---|
| exact formula (true hidden dpc, k) — ceiling | 0.039 | 0.99999 | — |  |
| LightGBM (window) | 2.419 | 0.99409 | ~1 (C++ export, M5); Python API 7890 |  |
| MLP | 2.518 | 0.99497 | 36 | 7105 |
| GRU | 2.447 | 0.99501 | 213 | 6177 |
| CfC (liquid, ncps) | 2.263 | 0.99594 | 945 | 23809 |
| LIF SNN (snntorch) | 3.388 | 0.99246 | 1133 | 8961 |
| ESN + ridge | 6.242 | 0.97045 | 215 |  |

**Findings**
* **CfC (closed-form continuous-time, ncps)** is the best learned forecaster: MAE −6 % vs LightGBM, −8 % vs GRU.
* GRU and MLP tie LightGBM; the **LIF SNN** (snntorch) is 40 % worse; the **ESN** reservoir 2.6× worse.
* Every learned model is ~60× worse than the server's **exact demand formula** with the true settings — which
  the bot already uses with dpc/k learned online (they converge within a few ticks, M1).
* Latency: all fit the tick budget (≥ 500 000 µs); the exported GBDT runs ~1 µs, CfC ~1 ms (Python).

**Adoption (WORKFLOW_DECISIONS 9.2): none.** CfC beats the GBDT on held-out maps and fits the budget, but it would
replace something 60× better. Where an NN could still matter: settings that change mid-game or opponents' hidden
state (not observable in our data); and the planned **SNN on bid event trains** (final price / P(contested)) needs
live auction event logs — the sim's auction has no bid sequence — so it waits for real-server runs (I1/X5).

Packages (installed locally with `uv pip`, `SIGNAL NEED` posted): torch 2.15 (CPU), ncps 0.0.2, snntorch 1.0.
