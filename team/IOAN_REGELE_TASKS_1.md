# IOAN_REGELE tasks

- [x] Verify the C++ runtime completes a live Java match and produces a finished flight record.
- [x] Verify the arena accepts C++ seats. The shared implementation landed on main in `faa97d3`.
- [x] Evaluate `cpp:fixed` against the configured Python champion. [C006](../workflow/reports/C006-20261204-142321.md) recorded 12 games, 48 completed C++ seats and a REJECT verdict.
- [x] I1 referee (C++ vs Python champion), runtime `c74f617`, 8 rotated games per scenario, live opponent league:
  [`cpp:baseline`](../workflow/reports/I1-cpp-baseline-20261204-171236-c47833bc.md) **REJECT** −2.08% (+1.5% / +0.7% / −8.5%;
  2 of 48 seats froze at tick 1 in hidden-70) and
  [`cpp:auction_a1` + M7 params](../workflow/reports/I1-cpp-a1-m7a-20261204-171241-4b438d0c.md) **ACCEPT** +14.40%
  (+12.2% / +23.2% / +7.7%, 0 errors, 0 zero-store, 48/48 seats finished). Promotion to champion = team decision (X);
  done: the humans chose combo A (C++ `auction_a1`), `team/ALGO_DECISIONS.md` §6.
- [x] I2 switch to `<name>/<topic>` branches: working on `ioan/opponent-league`.
- [ ] I3 finish deck + pitch numbers (milestone 6; needs final numbers).
- [ ] I4 AWS phase for big batches (milestone 6; needs an AWS account created by Ioan, `team/AWS_SETUP.md` Path B;
  X's step-by-step plan: `docs/research/REVIEW_AND_AWS_PLAN.md`).
- [x] I5 competition-day checklist: [`team/COMPETITION_DAY.md`](COMPETITION_DAY.md) + `python -m arena.preflight`.
- [x] I6 rules R1–R3 in the referee and the sim prior: SEQUENTIAL-only scenarios, 2 stores per team, 20 seats on
  40-store maps (`workflow/maps/final20-s*`, `arena.maps`), local teams 9–20 via the admin API (PR #2).
- [x] I7 20-seat referee field: 2 × each C++ zoo bot + 2 elite + 2 research + 2 candidate + 2 champion (PR #3).
- [x] I8 Simulation Dashboard `/simulator` (PR #4, #5, #7; README §8b): one-click runs, pause / step / speed up to
  40× incl. the auction, every bid, per-tick log, timeline, competition-day defaults.
- [x] I9 map generator + settings priors: normal priors around `generation.json`, 1–4 zones per store, capacity
  proportional to price, playing phase 450–550 ticks (PR #6).
- [x] I10 C++ crashes in dashboard runs: stale `engine/build` binary (built before X's fix `7afbe49`); 0 crashes
  after a rebuild; the bot catalog warns about old builds.
- [x] I11 docs refresh: READMEs (PR #8) and the other living `.md` files.
