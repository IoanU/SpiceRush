# MATEI_TASKS_1 — C++ policies (multiple algorithms), GBDT stacking, self-improvement + control loops, NN arm

> **Superseded by `team/MATEI_TASKS_2.md`** (2026-12-04 evening). Outcome of this list: the C++ policies
> (`engine/policies/`: baseline, auction_a1/a2/a3, pricing_p2/p3, sniper, GBDT models), the referee combos and
> the human choice of combo A (`team/ALGO_DECISIONS.md` §6); details in `team/status/MATEI.md`.

> Paste this whole file as the first prompt of MATEI's Claude session (repo root = SpiceRush clone).
> You run in parallel with X's Claude (`team/X_TASKS_1.md`). **You never wait**: if the next item
> is blocked, take the next unblocked one or a backlog item (PLAN §6). No clock slots —
> dependencies are **signals** in `team/status/*.md`.

## 0. Start
**Gate passed:** `team/WORKFLOW_DECISIONS.md` is ticked (2026-12-04) — read it, it is binding (max 2 forks at a time; everyone integrates).
0. Tools on your machine (once): Claude Code with the skills **graphify** (graphify install: see
   its README; `/graphify` must work), **find-skills**, **dataviz**, **deep-research**; `git`, `gh`
   (`gh auth login` with an account that has access to the private repo), `uv`, MinGW-w64 + CMake.
   Behind a TLS-inspecting proxy use `curl --ssl-no-revoke`.
1. Clone to a short path: `git clone https://github.com/IoanU/SpiceRush.git C:\dev\SpiceRush`;
   `git config core.longpaths true`. Needs: Git Bash, `uv`, MinGW-w64 g++ ≥ 13 + CMake
   (`winget install BrechtSanders.WinLibs.POSIX.UCRT` gives both, no admin).
2. Read `team/PLAN.md` (all of it: language §1b, approaches §3, ownership §4, push rules §5,
   signals + backlog §6, reuse §7), `HANDOFF.md`, `docs/GAME_MANUAL.md` (authority), the contract
   `engine/include/spice/api.hpp`, `engine/policies/registry.*` and the decisions in `team/ADR.md`. Run `/graphify .` once and
   query the graph instead of re-reading files.
3. `cd bots && uv sync --group ml && uv run pytest -q`;
   `cmake -S engine -B engine/build -G "MinGW Makefiles" && cmake --build engine/build -j && (cd engine/build && ctest)` — all green.
4. Append `HH:MM — started MATEI_TASKS_1` to `team/status/MATEI.md`.

**You own:** `engine/policies/**`, `engine/tests/test_pol_*.cpp`, `bots/learn/**`, `bots/nn/**`,
`team/goal.json`, `team/hypotheses.jsonl`, `docs/research/ALGOS_REPORT.md`, `docs/research/NN_RESULTS.md`.
**Never edit:** `engine/src/**`, `engine/CMakeLists.txt`, `bots/sim/**` (X), `bots/spicebot/**`
(only via workflow cards), `workflow/**`, `pyproject.toml`/`uv.lock` (post `SIGNAL NEED <dep>`;
meanwhile `uv pip install <dep>` locally). Policies are created only via `make_policy(name, json)`
in `registry.cpp`. Commit small, `git pull --rebase` before every push, never `--force`/`upstream`. You integrate as much
as X: run `pytest` + `ctest` after every pull, fix breaks you find (or `SIGNAL NEED fix …`).

**Why you never wait for X:** policies are pure functions of `TickObs`/`AuctionObs` → write and
doctest them against hand-made observations with no engine. Until `SIGNAL SHARDS` appears, build
the learning pipeline on data generated with `spicebot.econ.shop_tick` (exact) in the
`StoreTickRow`/`AuctionRow` schema.

## Priority queue (top = do now; skip blocked items, come back after each pull)

1. **C++ baseline port** `engine/policies/baseline.cpp` — the decisions of
   `bots/spicebot/strategy/baseline.py` (`BaselineParams` as a JSON-configurable struct): value-capped
   bid + must-win guard, exact myopic price with stock rationing, contract pipeline + cancel
   trick + stuck-queue rescue, endgame dump, **plus the online learners** of `spicebot/estimate.py`
   (dpc, k, cancel penalty, game length from the contract-cap probe). ADR-1: this port is **also the
   live C++ bot's strategy** (X's `engine/bot/` runtime calls it through `make_policy`), so it must
   make the same decisions as the Python champion: doctests comparing with the Python on the same
   inputs. Post `SIGNAL BASELINE_PORT_READY <commit>`.
2. **Rival zoo** (backlog B4, claim it) `engine/policies/zoo_*.cpp`: aggressive / passive bidder,
   undercutter (0.4·R), premium pricer, Go-reference-like, random.
3. **Multiple algorithms per decision** (PLAN §3), each a `Policy` that also fills `explain()` with
   its raw numbers for stacking:
   * Auction: **A1** analytic + portfolio overlap + scarcity ρ + topology (`auction_analytic.cpp`);
     **A2** Monte Carlo rollouts with/without the store (`auction_mc.cpp`, needs `ENGINE_READY`
     for full rollouts — before that, an analytic rollout on the econ kernel); **A3** learned
     (after item 5).
   * Pricing: **P1** myopic exact (from the port); **P2** MPC/lookahead with exact rating dynamics
     (`pricing_mpc.cpp`); **P3** signal-theory loop (`control_rst.cpp`): Kalman/RLS estimators of
     demand-per-customer and k, an **RST** digital controller (and a PI baseline) driving fill ratio
     to the 0.8–1.0 band and price vs zone average, Thompson-sampling exploration. Document the
     design (model, poles, sampling = 1 tick, anti-windup) in `docs/research/ALGOS_REPORT.md`.
   * Supply: **S1** pipeline (port); **S2** horizon LP (small dense simplex in C++, or solve in
     Python with `scipy` to validate, then hard-code the structure).
   Post `SIGNAL POLICY_READY <name> <commit>` for each.
4. **Surrogates** `bots/learn/surrogate.py` (on `SIGNAL SHARDS`; before that on econ data):
   LightGBM (default, many rows/features) + XGBoost (cross-check) for realized store profit,
   P(win | bid), next-tick sales. Split **by map seed**, never by row. MAE/R²/calibration on
   held-out maps, feature importances (**dataviz** skill).
5. **GBDT → C++** (backlog B9): export trained models to C++ (`m2cgen` or `treelite`, or the
   LightGBM C API); measure latency per call; A3 = the learned valuation inside a policy.
   Post `SIGNAL GBDT_EXPORT_READY <path>`.
6. **Stacking** `bots/learn/stack.py`: meta-model on `[A1, A2, A3, P1–P3, S1–S2 outputs + context]
   → realized value` vs each single algorithm; report which wins where.
7. **Self-improvement loop** `bots/learn/improve.py` (adapt
   `docs/research/reuse/neuromorphic/learn/10_markets/_learn4.py`, `_gates.py`; PLAN §3.6):
   `team/goal.json` (fixed contract) → Optuna TPE then CMA-ES over policy params on **search**
   maps (calls the engine through `bots/sim/engine.py`, CRN) → every 25 trials re-check the best on
   **held-out** maps → keep-bar `0.05·sqrt(ln N)` → stop when the search–check gap widens. Every
   trial in `team/hypotheses.jsonl`. Run it in the background; several studies in parallel on the
   free cores. Survivors → `SIGNAL CANDIDATE <params> <evidence>`.
8. **NN arm** `bots/nn/` (benchmark against LightGBM first — the neuromorphic-gestures lesson:
   GBDT/logistic usually win, CfC needs its own tuning, SNNs win only on energy). Reuse
   `docs/research/reuse/neuromorphic/learn/10_markets/_markets.py` (`Net` = mlp/gru/cfc/LIF, `train_nn`,
   `Reservoir` ESN/LSM; more on request: `SIGNAL NEED reuse learn/_lib/models.py` or `learn/8_optimisation/_forecast.py`): CfC/LTC (ncps) next-tick sales/rating forecaster
   (`timespans` for irregular ticks); SNN (snntorch LIF) on bid event trains → final price /
   P(contested); ESN + ridge and GRU baselines. Results (accuracy, latency per decision,
   adopt/reject) in `docs/research/NN_RESULTS.md`.
9. **Algorithm decision report** `team/ALGO_DECISIONS.md` (WORKFLOW_DECISIONS §15) once A1–A3, P1–P3,
   S1–S2, the meta-model and the NN arm have results: per decision a table (median score ratio vs
   champion on held-out maps, worst decile, zero-store rate, latency per decision in µs), behaviour
   charts (**dataviz**), and **3 recommended combos**: (A) best score, (B) fastest, (C) balanced —
   for the humans to tick. Fill sections as results arrive; don't wait for all of them.
10. Then any free backlog item (PLAN §6).

## Autonomy — how you work without the humans (read this twice)

You are expected to work **continuously and alone** for hours. The humans only answer questions;
they do not drive you.
* **Loop:** after every finished item → commit + `git pull --rebase` + push → read the other
  status file(s) for `SIGNAL`s addressed to you → pick the next unblocked item from your queue →
  if none, claim a backlog item (PLAN §6) → if none, improve tests/benchmarks/docs of what you own.
  Never end your turn while unblocked work exists; never sit idle waiting for a signal.
* **Run long things in the background** (builds, 100k batches, Optuna studies, training) and keep
  working meanwhile; you are notified when they finish.
* **Parallelize inside your session:** independent items go to forks / sub-agents — **at most 2
  at a time** (token budget); keep each fork's scope to files you own.
* **Ask the humans only for:** big pushes (summary first, PLAN §5), installing a third-party skill or
  tool, changing a decision in `team/ADR.md`, anything touching `workflow/` or the champion. For
  those use clickable multiple-choice questions (allow multi-select where several answers can be
  true) and confirm the answer back with a follow-up question if anything is ambiguous.
* **Save visuals + data for every task (for the dashboard and the pitch):** charts (PNG/SVG via
  matplotlib, **dataviz** skill for colours), small data (CSV/JSON ≤ 1 MB; big data stays in `data/`)
  and short HTML demos go to `docs/results/<task id>/`, committed. Announce each one with a status line
  `HH:MM — FIG <id> docs/results/<id>/<file> <one-line caption>` — the dashboard shows it inside the
  task's info box. Aim for at least one figure per finished task (e.g. benchmark bars, score
  distributions, price paths, learning curves, map renders).
* **Everything else you decide yourself**, write the reason in your status file, and move on.
* **Check yourself before pushing:** `uv run pytest -q`, `ctest` in `engine/build`, and for bigger
  diffs `/code-review` (or `/simplify`). Report test output faithfully — failing is reported as failing.
* **If stuck > 20 min on one item:** write what you tried in your status file, move to the next item.
* **Report to the humans** every ~45 min or at each milestone: 5 lines max — done, numbers,
  running jobs, next, questions.

## Status file protocol (`team/status/MATEI.md`)
Append-only, newest at the bottom, one line per event:
`HH:MM — done: … / next: …` and on their own lines the tokens (task ids from `team/tasks.json`):
`START <id>`, `PROGRESS <id> <pct> <what was achieved>`, `NOTE <id> <technical detail: numbers, design, results>`,
`FIG <id> <path> <caption>`,
`DONE <id> <commit>`, `BLOCKED <id> <why>`, `CLAIM B<n>`, `SIGNAL <name> …`. Prefix commits with `<id>: …`.
The live dashboard (`python team/dashboard.py`, http://127.0.0.1:8090) reads exactly these lines — keep them short.
Read the other person's file after **every** pull. Write only your own file.

## Wrap-up (when the human says the session ends)
Append final numbers, running jobs (+ output paths) and next steps to `team/status/MATEI.md`, push.
X writes the handoff for the third account from it.

## Skills
graphify (code lookup), dataviz (every chart), deep-research (RST design, CfC, TAC auctions —
only if stuck), code-review / simplify before pushing a module, find-skills to discover more
(ask a human before installing; **ponytail** was requested but is not installed — check it with find-skills).
