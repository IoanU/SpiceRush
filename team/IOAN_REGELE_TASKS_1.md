# IOAN_REGELE tasks

- [x] Verify the C++ runtime completes a live Java match and produces a finished flight record.
- [x] Verify the arena accepts C++ seats. The shared implementation landed on main in `faa97d3`.
- [x] Evaluate `cpp:fixed` against the configured Python champion. [C006](../workflow/reports/C006-20261204-142321.md) recorded 12 games, 48 completed C++ seats and a REJECT verdict.
- [x] I1 referee (C++ vs Python champion), runtime `c74f617`, 8 rotated games per scenario, live opponent league:
  [`cpp:baseline`](../workflow/reports/I1-cpp-baseline-20261204-171236-c47833bc.md) **REJECT** −2.08% (+1.5% / +0.7% / −8.5%;
  2 of 48 seats froze at tick 1 in hidden-70) and
  [`cpp:auction_a1` + M7 params](../workflow/reports/I1-cpp-a1-m7a-20261204-171241-4b438d0c.md) **ACCEPT** +14.40%
  (+12.2% / +23.2% / +7.7%, 0 errors, 0 zero-store, 48/48 seats finished). Promotion to champion = team decision (X).
- [x] I2 switch to `<name>/<topic>` branches: working on `ioan/opponent-league`.
- [ ] I3 finish deck + pitch numbers (milestone 6; needs final numbers).
- [ ] I4 AWS phase for big batches (milestone 6; needs an AWS account created by Ioan, `team/AWS_SETUP.md` Path B).
- [x] I5 competition-day checklist: [`team/COMPETITION_DAY.md`](COMPETITION_DAY.md) + `python -m arena.preflight`.
