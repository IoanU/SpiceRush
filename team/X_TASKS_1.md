# X_TASKS_1 — C++ simulator, maps, 100k+ games, visualization, integration

> **Status 2026-12-05** (from `team/status/X.md` and git): 1 engine core **done** (5038df8, ENGINE_READY);
> 2 C++ live runtime **done** (faa97d3; crash fix 7afbe49; https via `scripts/tls_tunnel.py`); 3 batch runner
> **done** (68f4854, SHARDS data/x3/final-5k); 4 map generator + priors **done** (20f5628; priors around
> generation.json and 450–550 ticks since PR #6); 5 real-server parity **done** (7fd4715, 392/392 team-ticks);
> 6 feeding MATEI's work **done** (277c826: candidates reach the referee as `cpp@` specs); 7 viz: map replay
> (X7) + the Simulation Dashboard (README §8b) — **partly**; 8 deck skeleton **open** (no `deck/` yet).

> Paste this whole file as the first prompt of X's Claude session (repo root = SpiceRush clone).
> You run in parallel with MATEI's Claude (`team/MATEI_TASKS_1.md`). **You never wait**: if the
> next item is blocked, take the next unblocked one or a backlog item (PLAN §6). No clock slots —
> dependencies are **signals** in `team/status/*.md`.

## 0. Start
**Gate passed:** `team/WORKFLOW_DECISIONS.md` is ticked (2026-12-04) — read it, it is binding (max 2 forks at a time; everyone integrates).
1. Read `team/PLAN.md` (all of it: language §1b, approaches §3, ownership §4, push rules §5,
   signals + backlog §6), `HANDOFF.md`, `docs/GAME_MANUAL.md` (authority), and the contract
   `engine/include/spice/api.hpp`. Run `/graphify .` once (code + docs) and query the graph
   instead of re-reading files.
2. `git pull --rebase`; `cd bots && uv sync --group ml && uv run pytest -q` (green);
   `cmake -S engine -B engine/build -G "MinGW Makefiles" && cmake --build engine/build -j && (cd engine/build && ctest)` (green).
3. Append `HH:MM — started X_TASKS_1` to `team/status/X.md`.

**You own:** `engine/src/**`, `engine/CMakeLists.txt`, `engine/third_party/**`,
`engine/tests/test_engine_*.cpp`, `bots/sim/**` (not the `api.py` signatures), `bots/viz/**`,
`deck/**`, `bots/tests/test_sim_*.py`, `team/PLAN.md`, `team/AWS_SETUP.md`, `pyproject.toml`/`uv.lock`,
`IOAN_REGELE*.md`. **Never edit:** `engine/policies/**`, `bots/learn/**`, `bots/nn/**` (MATEI),
`bots/spicebot/**` (only via workflow cards), `workflow/**` (only via `arena.board`).
Dependencies: header-only, vendored in `engine/third_party/` (doctest, nlohmann/json, cpp-httplib
already there). Downloads behind the corporate proxy: `curl --ssl-no-revoke`.

## Priority queue (top = do now; skip blocked items, come back after each pull)

1. **Engine core** `engine/src/engine.cpp` (+ `.hpp` internals) implementing `run_game`:
   * Port, reading the Java: `game-server/.../service/SimulationEngine.java`, `ContractService.java`,
     `AuctionService.java`, `ContractRefundCalculator.java`, `ScoringService.java`.
   * Tick order exactly as the manual (deliver → expire queued / activate by offeredPrice desc,
     whole contract must fit → expire active at endTick → shop → re-rate → score). Signed after t ⇒
     active t+1 ⇒ delivers t+2…endTick. Overflow discarded. Java `Math.round` half-up everywhere
     (see `econ.java_round`). Multi-zone shared shelf allocation (largest remainder, ties → lower
     zone id). Rating: fulfilment + sales-weighted zone price term (zone needs ≥ 2 selling stores).
   * Auction: SEQUENTIAL + ZONE_PARALLEL (batch closes by high bid desc, fallback to the next
     bidder who has cash and a free slot). Bidding model: each policy returns a cap; winner pays
     `min(cap, second_cap + increment)`; optional sniper noise.
   * `default_map()` from `game-server/src/main/resources/config/*.yaml` (embed as a generated
     header or parse the small YAML subset; no YAML library).
   * Allocation-free hot loop (reuse vectors), deterministic by seed (`std::mt19937_64` / splitmix).
   * Tests `engine/tests/test_engine_*.cpp` (doctest): the manual's contract timing example,
     refund 1 200, rating example, conservation of goods, determinism.
   * **Parity oracle:** `bots/tests/test_sim_parity.py` runs the same tiny scenarios through the
     C ABI and through `spicebot.econ` and asserts equality.
   * Push, then post `SIGNAL ENGINE_READY <commit>`.
2. **C++ live bot runtime** (ADR-1: full rewrite now) `engine/bot/**` → executable `spicebot_cpp`
   (`--server URL --api-key KEY --policy baseline --params '{}' --log-dir …`): port
   `bots/spicebot/client.py` (header auth, integer JSON, 429 + Retry-After, *uncertain write* =
   never blindly retry), `sse.py` (reconnect/backoff/resync), `state.py`, `bot.py` (phases,
   PLAYING detection before tick 1, contract-cap probe, one `on_tick` per tick after `contracts`),
   `sniper.py` (dedicated thread, warm connection, clock offset from Date-header binary search,
   margin = clamp(2·p90 RTT + 25, 30, 400) ms), `recorder.py` (same JSONL flight record so
   `arena.analyze` still works). Decisions come from `make_policy()` (MATEI's policies). Builds on
   Windows + Linux (cpp-httplib, nlohmann/json). Add an arena bot spec `cpp:<policy>[:<json>]` in
   `bots/arena/match.py` via a workflow card, so `arena.evaluate` can judge it against the Python
   champion. Can run in a fork/sub-agent in parallel with item 3.
3. **Batch runner + C ABI**: `engine/src/main.cpp` (`spicesim --games N --threads T --out data/sims/<run> --policies a,b,... --seed S`),
   extend `engine/src/capi.cpp` (`spice_run_batch`, `spice_run_one`) and `bots/sim/engine.py` (ctypes wrapper; ABI v1 + test already exist),
   `bots/sim/load.py` (shards → pandas). One `std::jthread` per core, common random numbers
   (same map/settings/seat for every compared policy), resumable shards (binary or CSV +
   a JSON manifest). Run the first 5k games in the background, post `SIGNAL SHARDS …`, then keep
   it running to **100k+** (repeat the signal at 50k, 100k).
4. **Las Vegas map generator** `generate_map(seed, players)` from `config/generation.json`
   (storesPerPlayer, populationPerPlayer ±%, targetStoresPerZone, zonesPerStoreDistribution,
   supplierCount ±%, supplierCapacityMultiplier, basePrices, no zone monopoly, duopoly allowed,
   shelf capacity vs remaining demand): sample, reject, resample until valid; count attempts.
   Players 6–20. **Monte Carlo priors** `sample_settings(seed)` with the ranges in PLAN §3.5.
5. **Real-server parity** (backlog B2) — `bash scripts/setup-tools.sh && bash scripts/build-server.sh
   && bash scripts/run-server.sh`, one `arena.match` with 4 baselines, replay its auction outcome +
   actions from the flight records in the engine, report per-tick diffs in `team/status/X.md`.
6. **Feed MATEI's work into the runs** (the Optuna loop itself is MATEI's): on `POLICY_READY`,
   include that policy in the next batch; on `CANDIDATE`, write the workflow card
   (`uv run python -m arena.board new …`) so the real-server evaluator judges it.
7. **Viz** (B6 — post `CLAIM B6` first) `bots/viz/board.py` → one self-contained HTML (inline SVG, no CDN): zones sized by
   population, stores linked to their zones and colored by owner, tick slider with price / stock /
   rating per store, our decisions (bid cap vs paid, prices, orders) from a trace or a flight
   record. Check `map-renderer/` first. **dataviz** skill for colors. Publish as an artifact.
8. **Deck skeleton** (B7 — post `CLAIM B7` first) `deck/` — FlowStage recipe (X's laptop only: `%USERPROFILE%/PycharmProjects/FlowStage/flowstage-starter/deck/build_deck.js`; if someone else claims B7, copy `build_deck.js` + `animate.js` to `docs/research/reuse/flowstage/` first;
   + `animate.js`: pptxgenjs, then OOXML entrance animations/transitions; `render_preview.ps1`).
   8–10 slides; every number read from `docs/research/*` at build time. **pptx** + **diagram-design** skills.
9. Then any free backlog item (PLAN §6).

## Integration duties (shared equally with MATEI; between items, every pull)
* `git pull --rebase`, read `team/status/MATEI.md` for `SIGNAL NEED …`, run `pytest` + `ctest`;
  fix integration breaks you find (or `SIGNAL NEED fix …` if they are in MATEI's files).
* Feed `team/ALGO_DECISIONS.md` with engine throughput and per-decision latency (C++ timers).
* Small green commits: push without asking. **Big pushes** (new subsystem, deps, anything in
  `workflow/` or the champion): show the humans a summary (what, tests, numbers), run
  `/code-review` on the diff, then push. Never `--force`, never push to `upstream`.
* Record throughput (games/s/core) and dataset sanity (score distribution, zero-store rate) in
  `docs/research/SIM_REPORT.md`.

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

## Status file protocol (`team/status/X.md`)
Append-only, newest at the bottom, one line per event:
`HH:MM — done: … / next: …` and on their own lines the tokens (task ids from `team/tasks.json`):
`START <id>`, `PROGRESS <id> <pct> <what was achieved>`, `NOTE <id> <technical detail: numbers, design, results>`,
`FIG <id> <path> <caption>`,
`DONE <id> <commit>`, `BLOCKED <id> <why>`, `CLAIM B<n>`, `SIGNAL <name> …`. Prefix commits with `<id>: …`.
The live dashboard (`python team/dashboard.py`, http://127.0.0.1:8090) reads exactly these lines — keep them short.
Read the other person's file after **every** pull. Write only your own file.

## Wrap-up (when the human says the session ends)
Write `IOAN_REGELE.md` (state, numbers, what works/doesn't, running jobs + output paths, exact
commands) and `team/IOAN_REGELE_TASKS_1.md` (same format as this file, incl. the Autonomy section and
the `docs/results/<id>/` + `FIG` rule; first items: finish/validate the C++ live bot
against the Python champion with `arena.evaluate`; switch to branches per ADR-3), summarize to the
humans, push.
