# Team plan — simulation-driven improvement of `spicebot` (2026-12-04)

Read `HANDOFF.md` (project state) and `docs/GAME_MANUAL.md` (the authority on rules) first.
This file is the plan both Claude sessions share. Tasks live in `team/<NAME>_TASKS_<n>.md`.
Status/communication lives in `team/status/<NAME>.md` (each person writes only their own file).
Decisions live in `team/ADR.md` and `team/WORKFLOW_DECISIONS.md` (ticked); the algorithm choice
after testing goes in `team/ALGO_DECISIONS.md`. Max **2 forks at a time** per session.

People: **X** and **MATEI** work in parallel; when the human ends the session (wrap-up trigger, §6),
X writes `IOAN_REGELE.md` and `team/IOAN_REGELE_TASKS_1.md` for the third account.

---

## 1. Where we are (summary of the reading)

* The bot (`bots/spicebot`) is complete and live-validated: exact econ port (`econ.py`), online
  learners for hidden settings (`estimate.py`), a sniper that is never late (`sniper.py`), a
  parameterized baseline strategy (`strategy/baseline.py`, `BaselineParams`).
* The 3-agent loop (`workflow/`) gates every change on the **real Java server**: candidate vs
  champion in the same games. Cards C001–C005 exist (C001 is being evaluated on another machine).
* **Bottleneck:** one real-server game takes ~75 s ⇒ ~50 games/hour/machine. We have one real
  map (Default, 8 zones / 24 stores) plus the organizers' generator config
  (`game-server/src/main/resources/config/generation.json`: 8 players, 3 stores/player,
  335 pop/player, ~4 stores/zone, 79% single-zone / 21% two-zone stores, 7 suppliers ±20%,
  capacity ×1.13, base price 22, **demandPerCustomer 1.66** ≠ the 1.5 default ⇒ the real map was
  generated with different settings than the defaults — exactly the kind of hidden setting we must
  sample over).
* Biggest known weaknesses (HANDOFF §7): heuristic auction valuation (no portfolio value, no
  topology, no scarcity), myopic pricing (rating is an investment), endgame supply, no rival model.

## 1b. Language: C++ is a must (decision 2026-12-04)

Every compute path is **C++20** (`engine/`): the simulator, the policies that run inside it, the
Monte Carlo / Las Vegas drivers, the decision kernels of the live bot, and GBDT inference.
Python stays only as glue where its libraries have no C++ equal (LightGBM/XGBoost *training*,
Optuna, torch for the NN arm, plotting) and as the **parity oracle** (`spicebot/econ.py` is
already exact; every C++ formula is tested against it).

| Option | Speed | Verdict |
|---|---|---|
| **C++20** (chosen) | fastest, no GC | g++ 16 + CMake 4 already on this machine (no admin); `-static` builds run anywhere and load from Python via `ctypes`; LightGBM/XGBoost have C APIs; GBDTs can be compiled to plain C++ (`m2cgen`/`treelite`) |
| Rust | ≈ C++ | memory-safe, `PyO3`/`maturin`; needs a toolchain install (no `cargo` here) — second choice |
| Go | ~1.5–3× slower than C++ in tight loops, GC pauses | already in the repo (`playbot/`); fine for networking, not for 100k-game simulation |
| Zig / Julia | fast | team has no experience; skip |

**Decided (ADR-1, `team/ADR.md`): the live bot is rewritten in C++ now.** The strategy is the
same `Policy` classes the simulator runs (`engine/policies/**`), so what is trained in 100k sims is
exactly what plays live; the runtime (HTTP + SSE + sniper, `engine/bot/**`, cpp-httplib +
nlohmann/json) is a port of `bots/spicebot/{client,sse,bot,sniper,state}.py`. The Python bot stays
as the reference/fallback until the C++ bot passes `arena.evaluate` on the real server.
(Measured earlier, HANDOFF §5c: the network RTT, not compute, dominates the last-second bid —
so the C++ runtime must keep the sniper's clock-offset logic, not just be fast.)
Binding (ADR-2): C ABI + `ctypes` + `spicesim` CLI, identical on Windows (.dll) and Linux (.so);
CI builds and tests both (`.github/workflows/ci.yml`).

Build: `cmake -S engine -B engine/build -G "MinGW Makefiles" -DCMAKE_BUILD_TYPE=Release && cmake --build engine/build -j`
(static link: `-static` — without it the .exe fails with exit 127, missing MinGW runtime DLLs).
Dependencies are header-only and vendored in `engine/third_party/` (nlohmann/json, cpp-httplib,
doctest for tests). Compute: **local first** (20 cores here); AWS only once the project is complete
(`team/AWS_SETUP.md`).

## 2. The idea in one picture

```
 generation.json ─► Las Vegas map generator ─► 100k+ (map × hidden settings × rival zoo) games
                              │                         │   (C++ simulator, < 1 ms per game,
                              ▼                         ▼    parity-tested vs the Java server)
                       viz: map + decisions     parquet datasets ─► LightGBM / XGBoost surrogates
                                                        │            + stacking of 2–3 algorithms
                                                        ▼
            self-improvement loop (Optuna/CMA-ES on sim, keep-bar rises with #trials, held-out maps)
                     + signal-theory loop (Kalman/RLS estimators, RST/PI price-fill controller)
                                                        │
                                                        ▼
         candidate params ─► workflow card ─► arena.evaluate on the REAL server ─► champion.json
```

The real server stays the judge. The simulator is a *search accelerator*: it ranks thousands of
candidates so the slow real-server evaluator only sees the best few.

## 3. Approaches per decision (2–3 each, all run; a GBDT meta-model picks/blends)

Each decision gets several independent algorithms. Each outputs a number (bid cap, price, order
qty). We log all outputs per decision in the sim, then train a LightGBM/XGBoost **meta-model
(stacking)** on `[algo outputs + context features] → realized value`; it predicts which answer
(or which blend) is best in that context. LightGBM when there are many features/rows (default,
faster on 100k+ rows); XGBoost as the cross-check.

### 3.1 Auction valuation (what is this store worth to *us*, given what we already own?)
| | Approach | How it works | Tested so far |
|---|---|---|---|
| A1 | Analytic | expected customers = Σ zones pop × rating share given expected owners; × dpc × margin at the myopic optimum × T; minus portfolio overlap with stores we already won; × scarcity factor ρ = teams·cap/stores | current baseline = A1 without portfolio/scarcity (haircut 0.5) |
| A2 | Monte Carlo rollout | for this store, simulate the rest of the game K times (priors on settings, rivals from the zoo) with and without it; value = quantile of the difference (risk-averse) | new |
| A3 | Learned surrogate | GBDT trained on 100k sim auctions: store features + auction context → realized store profit (and P(win at price b)); bid = argmax (value − b)·P(win) | new |
| A* | Meta | LightGBM on [A1, A2, A3, context] → realized value | new |

Hard constraint kept from the baseline: **never DNQ** (must-win guard), never commit cash needed for stock.

### 3.2 Pricing (per store, per tick)
| | Approach | How it works |
|---|---|---|
| P1 | Myopic exact (current) | argmax (p − v)·min(willing(p), stock) with exact rounding |
| P2 | Lookahead / MPC | exact sim of next H ticks incl. rating dynamics (fulfilment + price term) and the rivals' observed ratings; choose price path maximizing H-tick profit + terminal rating value |
| P3 | Control loop (signal theory) | Kalman/RLS tracks demand-per-customer and k online; an **RST** (polynomial R-S-T digital controller) or PI loop drives the fill ratio sold/willing to the 0.8–1.0 band and the price relative to the zone average; Thompson-sampling exploration replaces the fixed ±6% |

### 3.3 Supply (contract sizing/timing, endgame)
| | Approach | How it works |
|---|---|---|
| S1 | Pipeline + cancel trick (current) | rolling coverage, cancel at endTick−1 |
| S2 | LP over the horizon | `scipy.optimize.linprog`/MILP: choose qty per (supplier, start tick) to cover forecast sales with shelf caps, capacity, cash, and the endgame value of leftover stock |
| S3 | Learned endgame | GBDT predicts leftover units vs order size in the last d ticks from sim data |

### 3.4 Neural networks (research arm, gated like everything else)
From `neuromorphic-gestures` (paths in §7): the lesson there was GRU/TCN usually win on accuracy,
**LightGBM and logistic regression are hard to beat**, CfC needs its own tuning, SNNs win only
on energy. So: benchmark every NN against the GBDT first; adopt only if it beats it on held-out maps.
* **LNN / CfC (ncps)**: online demand/rating forecaster (irregular-time aware via `timespans`),
  and a rival-behaviour model (predict a rival's next bid / price from the tick stream).
* **SNN (snntorch LIF)**: event-driven auction model — bids as spike trains per round →
  predict final price / P(contested). Cheap, interesting for the pitch; low expected gain.
* **ESN/reservoir + ridge** as the cheap temporal baseline; **MLP/GRU** as the standard ANN.
* **World-model + MPPI** (template: `_brains.py`) as an alternative to P2.

### 3.5 Simulation methods
* **Monte Carlo**: sample (map, settings, rival mix, seat) from priors (`sim.priors`), play, record.
  Priors: dpc ∈ [1.0, 2.2], k ∈ [2, 4], penalty ∈ {10..50}%, T ∈ {30..200}, teams 6–20,
  cap 1–3, SEQUENTIAL/ZONE_PARALLEL, initial rating 2.5–3.5.
* **Las Vegas**: randomized algorithms whose *output is always correct*, only the running time is
  random — (1) map generation by rejection until every constraint of `generation.json` holds
  (population ±%, stores/zone, multi-zone distribution, no monopoly zone, capacity vs demand);
  (2) auction-plan search: random restarts of a portfolio choice verified by the exact simulator,
  stop at the first plan that passes the must-win + cash constraints.
* **Common random numbers**: candidate and champion always play the same (map, settings, seats).
* **Rival zoo** (so we don't overfit to self-play): baseline, aggressive bidder, passive
  bidder, undercutter (prices at 0.4R), premium pricer, reference Go-bot logic (ported), random.

### 3.6 Self-improvement loop (adapted from neuromorphic-gestures `_learn4.py` / `_gates.py`)
1. `team/goal.json` — the fixed success contract (objective = median score ratio vs champion over
   held-out maps; worst-decile ratio ≥ 0.97; zero-store rate not higher). The loop cannot edit it.
2. Optuna (TPE, then CMA-ES) proposes `BaselineParams` + new policy params; each trial plays
   N sim games with common random numbers on **search** maps.
3. Every 25 trials the best is re-checked on **held-out** maps; keep-bar rises with the number of
   trials (`0.05·sqrt(ln N)` relative gain), stop when the search–check gap widens (overfitting).
4. Log every trial in `team/hypotheses.jsonl` (one-variable changes when possible).
5. Survivors → a `workflow/cards/Cxxx` card → real-server `arena.evaluate` → champion.

## 4. Parallel work split (no waiting, no conflicts)

**Rule: disjoint file ownership.** Each person (and their Claude) writes only their own paths.
Both commit to `main` in small commits and `git pull --rebase` before every push; with disjoint
paths a rebase never conflicts. Never `--force`. Never push to `upstream`.

| Area | Owner | Paths |
|---|---|---|
| C++ simulator core (tick loop, contracts, auction), map generator, Monte Carlo/Las Vegas batch runner, C ABI, CMake | **X** | `engine/src/**`, `engine/CMakeLists.txt`, `engine/third_party/**`, `engine/tests/test_engine_*.cpp` |
| Python glue: ctypes wrapper, parity tests vs `econ.py`, dataset loader | **X** | `bots/sim/**` (except `api.py`), `bots/tests/test_sim_*.py`, `data/` (git-ignored) |
| Reuse copies, sim report | **X** | `docs/research/reuse/**`, `docs/research/SIM_REPORT.md` |
| Visualization (map + decisions), animated deck | **X** | `bots/viz/**`, `deck/**` |
| Coordination docs, handoff, deps (both push and integrate) | **X** | `team/PLAN.md`, `team/AWS_SETUP.md`, `IOAN_REGELE.md`, `team/IOAN_REGELE_TASKS_*.md`, `bots/pyproject.toml`, `bots/uv.lock` |
| Policies in C++ (baseline port, rival zoo, A1–A3, P1–P3, S1–S2, RST/Kalman controller) | **MATEI** | `engine/policies/**`, `engine/tests/test_pol_*.cpp` |
| GBDT surrogates + stacking (Python training → C++ inference), Optuna/self-improvement loop | **MATEI** | `bots/learn/**`, `team/goal.json`, `team/hypotheses.jsonl`, `docs/research/ALGOS_REPORT.md` |
| NN research arm (CfC/LTC, SNN, ESN, GRU) | **MATEI** | `bots/nn/**`, `docs/research/NN_RESULTS.md` |
| C++ live bot runtime (HTTP/SSE/sniper/state port, `spicebot_cpp` executable) | **X** (after the engine core; IOAN_REGELE continues it) | `engine/bot/**` |
| Shared contract | both, additive only | `engine/include/spice/api.hpp` + its Python mirror `bots/sim/api.py` (announce changes in your status file first) |
| Existing loop | unchanged | `workflow/**` — only via `arena.board` and the role prompts |
| Bot runtime | nobody this session | `bots/spicebot/**` changes only through a workflow card on an `exp/*` branch |

**How MATEI never waits for X:** `engine/include/spice/api.hpp` (already committed) fixes every
signature. Policies are pure functions of `TickObs`/`AuctionObs` → they compile and unit-test
against hand-made observations with no engine. Until the engine lands, MATEI also (a) prototypes
the learning pipeline on data from `spicebot.econ.shop_tick` (exact) in the `StoreTickRow`/
`AuctionRow` schema, (b) writes the GBDT→C++ export path. **How X never waits for MATEI:** the
engine ships with a minimal built-in `FixedPolicy` (constant price, fixed orders, value bid) for
its own tests the placeholder `fixed` policy already in `engine/policies/registry.cpp`; X never
writes policies — big runs switch to `baseline` on `SIGNAL BASELINE_PORT_READY`.
Both link into one binary via a registry (`engine/policies/registry.cpp`, MATEI-owned): X never
includes a policy header directly.

**Communication:** `team/status/X.md` and `team/status/MATEI.md`, append-only, newest at the
bottom: `HH:MM — done / next`, plus the §6 tokens (`SIGNAL …`, `CLAIM B<n>`, `DONE B<n> <commit>`)
as the first word of their own line. Read the other file after
every `git pull`. Need something from the other side? Write it there; never edit their paths.

**Dependencies:** X owns `pyproject.toml`/`uv.lock`. Already added: group `ml` (numpy, pandas,
pyarrow, scipy, scikit-learn, lightgbm, xgboost, optuna, matplotlib, joblib). MATEI needs torch,
ncps, snntorch → ask in the status file; until then install locally with
`uv pip install torch ncps snntorch` (not committed).

**Compute:** local first, AWS later (`team/AWS_SETUP.md`, only once the project is complete). 20 cores here. Long jobs run in the background (`run_in_background`), one
C++ batches: `spicesim --threads <cores−2>`; Python jobs (LightGBM `n_jobs`, Optuna) share the remaining cores. Train several models in parallel
(LightGBM uses `n_jobs`; give each concurrent job a share). Big outputs go to `data/`
(git-ignored); commit only summaries (`docs/research/*.md`, small json).

## 5. Merges and pushes

* **Everyone integrates (equal effort):** each session pulls, runs `uv run pytest -q` **and** `ctest`
  (engine/build), pushes; a break in the other's files → `SIGNAL NEED fix …`. CI
  (`.github/workflows/ci.yml`) must stay green on Linux + Windows.
* Small commits (one module or test at a time) need no human approval if tests are green.
* **Before a big push** (new subsystem, deps, anything touching `workflow/` or the champion):
  post a summary to the humans first (what changes, test results, numbers) and push after a
  short self-review (`/code-review` on the diff). Humans intervene only when asked.
* Commit message: `<area>: <what>` + the repo's co-author trailer.

**Visuals (everyone, incl. IOAN_REGELE):** every task saves charts + small data to `docs/results/<task id>/`
and posts `FIG <id> <path> <caption>` in its status file; the dashboard shows them in the task's info box
and the deck/pitch reuses them.

## 6. Scheduling: events, not clock times (nobody ever waits)

There are **no time slots**. Each person works down their own priority queue
(`team/<NAME>_TASKS_<n>.md`). Work that depends on the other side starts on a **signal** in the
other's status file, never on a guessed time. When your next item is blocked, you do not wait:
take the next unblocked item, or pull one from the shared backlog below. Re-check signals after
every `git pull --rebase` (at least after every commit, and every ~15 min during long jobs).

**Signals** (one line in your own `team/status/<NAME>.md`, exact token first so `grep` finds it):

| Signal | Posted by | Unblocks |
|---|---|---|
| `SIGNAL ENGINE_READY <commit>` | X | MATEI runs its policies inside the real engine (A2 rollouts, P2, end-to-end tests) |
| `SIGNAL SHARDS <path> <n_games>` | X (repeat as shards grow: 5k, 50k, 100k+) | MATEI trains surrogates / stacking on real sim data |
| `SIGNAL BASELINE_PORT_READY <commit>` | MATEI | X uses the C++ baseline + zoo in the big runs instead of `fixed` |
| `SIGNAL POLICY_READY <name> <commit>` | MATEI | X includes it in the next batch / Optuna driver |
| `SIGNAL GBDT_EXPORT_READY <path>` | MATEI | X links compiled models into the runner / live kernels |
| `SIGNAL LIVE_BOT_READY <commit>` | X | MATEI checks the baseline port end-to-end live (same decisions as the Python bot in one local match) |
| `SIGNAL ABI <version> <commit>` | X | MATEI's Python loop uses the new C-ABI calls (`spice_run_one` / `spice_run_batch`) |
| `SIGNAL NEED <what>` | anyone | the other side does it when they next pull (e.g. a dep in `pyproject.toml`) |
| `SIGNAL CANDIDATE <params> <evidence>` | MATEI | X writes a workflow card for the real-server evaluator |

**Shared backlog** (always-available work; claim by posting `CLAIM B<n>` in your status file
after `git pull --rebase` — first claim pushed wins; mark `DONE B<n> <commit>`):

| # | Item | Notes |
|---|---|---|
| B1 | C++ ports of `econ.py` worked examples as doctests | rating 3.013889/2.981778, refunds 1 200 / 800-400, allocation 3/4 — **done (engine doctests, X1)** |
| B2 | Real-server parity run: one `arena.match`, replay in the engine, report diffs | needs JDK via `scripts/setup-tools.sh` — **done (X5, `bots/sim/replay_parity.py`, 392/392 team-ticks)** |
| B3 | Map ZIP export (`to_zip`) + upload 3 generated maps to the local server, add them to `workflow/scenarios.json` via a card | — **done (`arena.maps`, `workflow/maps/final20-s*`, scenarios)** |
| B4 | Rival-zoo policies (aggressive/passive bidder, undercutter, premium pricer, Go-like, random) | C++ under `engine/policies/zoo_*.cpp` — **done (`engine/policies/zoo.cpp`, live referee opponents)** |
| B5 | Benchmark: games/s per core, profile the hot loop (`perf`-free: `-pg` or timers) | — **done (X3 throughput; profile in `docs/research/REVIEW_AND_AWS_PLAN.md`)** |
| B6 | Viz: map + decisions HTML from a sim trace / flight record | `bots/viz/` — **partly (X7 map replay; live view = Simulation Dashboard, README §8b)** |
| B7 | Deck skeleton (FlowStage recipe) | `deck/` — **open** |
| B8 | Literature notes: RST controller design, TAC SCM/AA auction valuation | `docs/research/` — **done (X: `docs/research/SOURCES.md`, IDEAS_DOSSIER, FINDINGS_RESEARCH)** |
| B9 | GBDT → C++ inference: `m2cgen`/`treelite` vs LightGBM C API, latency per call | — **done (`engine/policies/gbdt_models.cpp`)** |
| B10 | Statistical gates in Python (paired t on CRN pairs, deflated gain, PBO) | port `docs/research/reuse/neuromorphic/learn/10_markets/_gates.py` — **done (`bots/learn/gates.py`)** |

**Wrap-up trigger** (not a time): when the human says the session is ending (target ~15:15–15:30),
X writes `IOAN_REGELE.md` + `team/IOAN_REGELE_TASKS_1.md`; MATEI posts final numbers. Long
background jobs keep running and are listed in the handoff with their output paths.

## 7. Reuse from `neuromorphic-gestures`

That project is only on X's laptop. Only the 3 files really needed are **copied into the repo**
(`docs/research/reuse/neuromorphic/learn/10_markets/`: `_gates.py`, `_learn4.py`, `_markets.py`,
marked ✅ below); the rest stays on the laptop — post `SIGNAL NEED reuse <file>` and X copies it.

| What | Where | Use here |
|---|---|---|
| Model zoo (MLP, TCN, GRU/LSTM/CfC/LTC via ncps, LIF/ALIF SNNs, LSM) | `learn/_lib/models.py`, `learn/_lib/trainer.py` | NN arm |
| ✅ GRU/CfC/LIF regressor + `train_nn` (AdamW, OneCycle, Huber, inner-val checkpoint), `Reservoir` ESN | `learn/10_markets/_markets.py` (l. 420, 538, 596) | demand/rival forecasters |
| Streaming forecasters (`LiquidForecaster`, `ESN`, `SpikingReservoir`) | `learn/8_optimisation/_forecast.py` | per-tick online forecast |
| CfC with irregular `timespans` | `learn/9_hardware_benchmarks/_nodes.py` | irregular tick timing |
| World model + MPPI with online fine-tuning | `learn/6_robotics/_brains.py` | alternative to P2 |
| Level-crossing event encoding; 8-channel tick spikes | `learn/7_industrial_iot/_turbofan.py` l. 222; `learn/10_markets/_ticks.py` | SNN inputs from bids/prices |
| Sweep runner (resumable CSV, multi-seed, pareto) | `learn/_lib/sweep.py`; `_runlog.py` | experiment tracking |
| ✅ Self-improvement: `goal.json` + `hypotheses.jsonl` + search/check folds, rising keep-bar, overfit stop | `learn/10_markets/_learn4.py`, `_improve_stage.py` | §3.6 |
| ✅ Statistical gates (paired t, deflated Sharpe, PBO) | `learn/10_markets/_gates.py` | acceptance of sim candidates |
| Lessons | `learn/10_markets/docs/core/INSIGHTS.md`, `REPORT_NEURO_JUDGE.md`, `REPORT_MONTECARLO.md` | GBDT first; resampling shows ranges not edges; held-out + placebo or it didn't happen |

## 8. Skills and tools for the Claude sessions

Installed and relevant: **graphify** (`/graphify bots` — build a knowledge graph of the code first;
query it instead of re-reading files), **find-skills** (look for more; behind the corporate
proxy `npx skills find` hangs — use web search for skill names), **pptx** (deck), **dataviz**
(every chart), **diagram-design** (architecture/flow diagrams for the deck), **deep-research**
(literature: TAC/Power TAC, RST control, LNN/SNN), **code-review** + **simplify** (before big
pushes), **loop** (self-paced background loops), **workflow-authoring** (only if a human asks
for a multi-agent workflow), **brag** (HyperFrames promo video, optional for the pitch).
Requested but **not installed on this machine**: **ponytail** — install with find-skills if it
exists (ask the human before installing any third-party skill). FlowStage's animated deck recipe
(pptxgenjs + OOXML animation injection, PowerPoint COM preview/video export) is in
`%USERPROFILE%\PycharmProjects\FlowStage\flowstage-starter\deck\` on X's laptop (`build_deck.js`,
`animate.js`, `render_preview.ps1`, `make_video.ps1`).

## 9. Risks

* **Sim–server mismatch** → everything learned is wrong. Mitigation: parity tests on flight
  records (same map/settings/actions ⇒ same sales/ratings/cash to the unit) before any dataset.
* **Overfitting to self-play / one map** → rival zoo, held-out generated maps, real-server gate.
* **Learned models in the live bot** must load in < 100 ms and never block the tick or the
  sniper; fallback to the analytic answer on any exception.
* The competition rules are the authority; nothing here changes `GAME_MANUAL.md` semantics.
