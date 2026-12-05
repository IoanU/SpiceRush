# MATEI_TASKS_2 — final checks before Sunday (updated 2026-12-05 by X)

> Paste this whole file as the first prompt of the next MATEI Claude session (repo root = SpiceRush clone).
> Same rules as `team/MATEI_TASKS_1.md` (status protocol, signals, never wait, max 2 forks, FIG per task,
> ask the humans only for big pushes / installs / ADR / workflow / champion). Read first: the newest lines of
> `team/status/MATEI.md`, `team/status/X.md`, `team/status/IOAN_REGELE.md`, then `docs/RULES_UPDATE.md`,
> `team/ORGANIZER_FACTS.md`, `team/ALGO_DECISIONS.md` and `docs/research/ALGOS_REPORT.md`.

## 0. State of the project

**Champion = combo A, live in C++** (`workflow/champion.json`: `spicebot_cpp` + `auction_a1`, tuned M7 params +
cash rescue + S2 + guard). Chosen by the team after the real-server referee accepted it (+12.4 %).

**Rules changed on 2026-12-04** (`docs/RULES_UPDATE.md`, `team/ORGANIZER_FACTS.md`):
* R1 SEQUENTIAL auctions only (ZONE_PARALLEL paths incl. `must_win_spread` are dead code at runtime);
* R2 at most 2 stores per team; R3 final = **20 teams, 40 stores**, 3 rounds on 3 different maps;
* playing phase ≈ **500 ticks** ("don't rely on it"), tick ≈ 2 s, auction round ≈ 10 s; rivals' prices are
  not visible to players (only ratings).
The engine prior (`sample_settings`: 20 teams, SEQUENTIAL, 2 stores/team, T 30–600) and the referee
(20 seats on `workflow/maps/final20-s*.zip`, 2 × each C++ zoo bot + elite + research + 2 cand + 2 champ;
use ≥ 8 games per scenario) already follow the new rules.

**Done since MATEI_TASKS_1 (by the team):**
* C++ tick-1 crash FIXED by X (`7afbe49`: httplib thread_local objects destroyed after their TLS was freed
  on sniper-thread exit → heap corruption); defensive store-id guards added in `engine/policies/**`;
  `arena.match` flags crash exits.
* X5: the C++ engine matches the real server exactly on replayed live games (784/784 store-ticks).
* B10 statistical gates (`learn.gates`: bootstrap CI, sign test, p10, zero-store); B3/B5/B8 done by X.
* X's loops on final-like batches (2 000 paired games/field, 20 teams, 500 ticks, my `compare`-style
  pairing + gates): **A+2** (= A + hold price + 5-credit discount from tick 250, param `discount_off_last`,
  `price_discount_long_frac` off) beats champion A by ×1.164 / ×1.142 / ×1.150 at 500 ticks under max-bid /
  sniper / mixed auctions, 0 zero-store; robust to 10–15 zoo seats and to 12 copies of A as rivals.
  Real-server referee A+2 vs A started at 21:03 (X13) — check its verdict.
* Game-length prior: keep 50 + the tick-1 contract-cap probe (X: prior 500 loses, cash binds; mine: knowing
  T at auction time does not help — `docs/results/game-length/known_T.json`).

**Key lessons from session 1 (still valid):** money is in cash + the auction bid level, not in pricing
models or valuation accuracy (A1 ≈ A2 ≈ A3, stacking adds nothing, P2/P3 neutral, the exact demand formula
beats every NN by ~60×). Details: `docs/research/ALGOS_REPORT.md`, `docs/research/NN_RESULTS.md`.

## Start of day (this machine: Arch Linux, zsh)
```
cd ~/Repositories/contests/SpiceRush && git pull --rebase
source scripts/env.sh                      # JDK 25 / Maven / Go / uv / gh from .tools/ (zsh + bash)
cmake -S engine -B engine/build -G Ninja && cmake --build engine/build -j && (cd engine/build && ctest)
cd bots && uv sync --group ml && uv pip install -q cmaes torch ncps snntorch --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple
uv run pytest -q                           # 90+ green
```
(`uv sync` removes the locally installed extras until X adds them to pyproject — re-install as above.)
Local only: graphify graph in `graphify-out/` (`graphify query "…"`), rebuilt by local git hooks; branch
`integrate/ioan-league` is obsolete (Ioan merged PR #1) and can be deleted.

## 0b. Update 2026-12-05 (read this before §0, which is from yesterday)
* **Champion is still combo A.** Two candidates were rejected by the referee rule:
  * A+2: final-500 ×1.186, default-50 ×0.930;
  * A-disc: final-500 ×1.371 by median but only ×1.086 by mean, 8 seats per side, not significant;
    its default-50 run was a test of the champion against itself (identical code path), and it still showed −6%.
* **The referee rule gives false rejections:** it compares unpaired medians with a 3% veto.
* **Final-like simulator:** A+2 vs A is ×1.169 [1.159, 1.182] at 500 ticks (fresh seeds, 4,000 paired games).
* **But a new field result:** in X's map page's paired test (organizers' default map, 8 teams, our 7 rivals,
  500 ticks, 20 games), A-disc came out ×0.968 [0.926, 0.988]. So the discount's gain depends on the field.
* **Organizers' API change:** `zones[].storeIds` in `GET /game/state`. Merged; both bots read it; the bot now
  knows the full topology during the auction. Rebuild the Java server
  (`bash scripts/build-server.sh` after `git pull`).
* **Game length:** organizers say ~500 ticks, may differ per match. `sample_settings` now draws 450–550
  (Ioan, `0988c1a`).
* **New tools:**
  * `deploy/aws/make_jobs.py` (configs from champion.json);
  * `learn.gates`;
  * dashboard `/map` (journey + `/api/compare` paired replays) and `/deck` (presentation).

## Old queue — status check (2026-12-05)
| # | Point | State |
|---|---|---|
| 1 | A+2 referee verdict → champion support | closed: rejected; champion unchanged; decision now waits for X19 (AWS) |
| 2 | Make my sim tools final-like | still needed, but cheaper: use X's batch runner + `learn.gates` instead of porting compare.py |
| 3 | Pricing in crowded 20-team fields | still needed, now sharper: see new item 3 (why the discount loses on the default 8-team field) |
| 4 | M10 retrain GBDT (optional) | optional; only if it can change a decision |
| 5 | SNN / sequence models on live bid trains | low priority (does not change Sunday's bot) |
| 6 | Rating-sensitivity learner | only if the organizers change `ratingDeltaScale`; parked |
| 7 | Wrap-up | as always |

## Priority queue (new)
1. **Linux check of the competition bot** (the board's final goal says "tested on Linux + Windows"; this is
   the only Linux box).
   * `git pull`, then rebuild the engine, the C++ bot and the server.
   * Run `ctest` and `pytest`.
   * Run one 20-seat match on a `workflow/maps/final20-s*.zip` map with the champion
     (`bash scripts/run-champion.sh`): 0 errors, check that topology is true at the lobby.
   * Run `arena.preflight` (`team/COMPETITION_DAY.md`).
   * Test the https path: `scripts/tls_tunnel.py` against a self-signed TLS front.
   * Post `DONE` with the evidence.
2. **Fix the referee rule** (`bots/arena/evaluate.py`), so it stops rejecting on noise:
   * use paired per-game ratios (same game, candidate seats vs champion seats);
   * bootstrap the CI over games, not seats;
   * veto a scenario only if the upper CI bound is < 0.97;
   * keep the old numbers in the report for comparison;
   * add tests;
   * ADR-level change: post `SIGNAL` and let the humans approve before it decides anything.
3. **Why does the long-game discount lose on the default 8-team field?**
   * Paired batch runs comparing A vs A-disc vs A+2 across these field types:
     * default 24-store map with 8 teams;
     * generated 40-store map with 20 teams;
     * rival mixes.
   * Use the batch runner, or the dashboard's `/api/compare?step=Adisc&games=40`.
   * Find which stores or rivals cause it (low competition → the discount just gives money away?).
   * Propose a guard, for example a discount only when the zone has ≥ k rival stores. The guard must pass
     `learn.gates` on fresh seeds in both fields.
   * Report in `docs/research/ALGOS_REPORT.md` and post `SIGNAL`.
4. **(old 2) Final-like sim tools:** retire or redirect `compare.py`'s 8-team default, or point it at the
   batch runner.
5. **(optional) M10, SNN, rating learner:** only if items 1–3 are done.
6. **Wrap-up** when the human ends the session: final numbers, running jobs and next steps in
   `team/status/MATEI.md`.
