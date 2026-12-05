# MATEI_TASKS_2 — after the champion switch (updated 2026-12-04, 22:55 EET)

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
uv run pytest -q                           # 89+ green
```
(`uv sync` removes the locally installed extras until X adds them to pyproject — re-install as above.)
Local only: graphify graph in `graphify-out/` (`graphify query "…"`), rebuilt by local git hooks; branch
`integrate/ioan-league` is obsolete (Ioan merged PR #1) and can be deleted.

## Priority queue

1. **[closed 2026-12-05: A+2 vs A was REJECT (final-500 ×1.186, default-50 ×0.930), and so was
   A+discount vs A; combo A stays champion — `workflow/reports/Aplus2-*`, `Adisc-*`]**
   **A+2 referee verdict (X13) → champion support.** If ACCEPT and the humans approve the switch, verify the
   new champion live (one 20-seat local match on a `final20` map, 0 errors) and run `arena.preflight`
   (`team/COMPETITION_DAY.md`). Never switch the champion yourself.
2. **Make my sim tools final-like.** `bots/learn/compare.py` (and `improve.py`, `datagen.py`, `stack.py`,
   `zoo_eval.py`) still play **8-team** fields and the 24-store Default map every 4th game. Move them to
   20 seats on 40-store generated maps (`generate_map(seed, 20, stores_per_player=2)`, or reuse X's batch
   runner + `learn.gates`), keep `--regime cap|sniper|mixed`, and re-check one decision with it (A+2 vs A) to
   show parity with X's numbers. Anything decided only on the old 8-team / ZONE_PARALLEL prior is direction only
   (Ioan's SIGNAL 19:04).
3. **Pricing in crowded 20-team fields.** Ioan's smoke games: `zoo_premium` (fixed 0.85 × R) beat the baseline
   once; X's A+2 found the opposite (a late discount helps). Settle it with paired final-like games: P1 vs
   fixed-fraction prices vs A+2's discount, per field type; report in ALGOS_REPORT.
4. **M10 (optional, board): retrain the GBDT surrogates on final-like data** (500 ticks, 20 teams) —
   only if it can change a decision. Expected not to (A3 tied A1; the bid level, not the valuation, decides).
   If done: `datagen.py` with the new prior → `surrogate.py` → `export_gbdt.py`, then A3 vs A+2 in paired games.
5. **SNN / sequence models on live bid event trains** (M8 leftover): the 20-seat referee runs now produce
   real auction event logs (`runs/*/Team_*/bot-*.jsonl`, `auction` events) → final price / P(contested);
   LightGBM first, then LIF SNN / CfC; results into `docs/research/NN_RESULTS.md`.
6. **Rating-sensitivity learner** (only matters if the organizers raise `ratingDeltaScale`): infer the price
   term's scale online from our own rating changes; feed it to P2; `compare.py --override`.
7. Wrap-up when the human ends the session: final numbers, running jobs, next steps in
   `team/status/MATEI.md`.
