# Referee rule fix: paired per-game ratios (MATEI item 2, 2026-12-05) — awaiting human approval

`bots/arena/evaluate.py` now computes two rules on every evaluation and reports both; `--rule` picks the one
that decides. **Default stays `median` (old rule) until the humans approve `paired`** (ADR-level change).

**Old (`median`)**: per scenario, median of all candidate seats / median of all champion seats (unpaired
across games); a scenario below 0.97 vetoes. With 2 seats per side and +-40 % game-to-game level swings (map,
rivals, settings) this rejects on noise: the A/A run (champion vs itself) was REJECTED.

**New (`paired`)**:
* per game g: r_g = median(candidate seats) / median(champion seats) **in the same game** (same map, rivals,
  settings: the game level cancels);
* scenario ratio = median of r_g; 95 % CI by bootstrapping **games** (not seats);
* a scenario vetoes only if its CI upper bound < 0.97 (a clear regression);
* gain = mean of scenario ratios - 1; REJECT if <= -2 %; **ACCEPT needs gain >= 2 % and the pooled 95 % CI of
  the gain above 0** (games resampled within scenarios), else INCONCLUSIVE (= play more games);
* unchanged vetoes: candidate errors, more zero-store games, worst score < 90 % of the champion's worst.

Old reports can be re-decided without games: `uv run python -m arena.evaluate --rescore workflow/reports/*.json`
(old JSON has no per-game grouping -> scores are split into equal chunks per run directory, which is how
`evaluate` appended them).

## Every stored report, re-decided (rescore.txt)
| report | stored (old rule) | paired rule | paired gain [95 % CI] |
|---|---|---|---|
| A/A: league-py-champion (champion vs itself) | REJECT | INCONCLUSIVE | +4.0 % [-7.9, +19.8] |
| A-disc vs A | REJECT | INCONCLUSIVE | +1.9 % [-13.5, +21.9] |
| A+2 vs A | REJECT | INCONCLUSIVE | +7.2 % [-0.5, +25.2] |
| C001 | ACCEPT | INCONCLUSIVE | -0.4 % [-3.2, +14.5] |
| combo A | ACCEPT | ACCEPT | +9.6 % [+2.3, +21.8] |
| combo C | ACCEPT | ACCEPT | +8.0 % [+3.2, +16.6] |
| I1 cpp a1-m7a | ACCEPT | ACCEPT | +12.8 % [+4.0, +21.8] |
| C006, Aplus (crash era), I1-cpp-baseline, league-baseline | REJECT | REJECT | errors / worst-score vetoes |

Reading: the paired rule no longer rejects the champion against itself, keeps every earlier ACCEPT that
decided the champion (combo A/C), and turns the old noise-REJECTs of A-disc / A+2 into "play more games".
C001's +4.9 % ACCEPT becomes INCONCLUSIVE (paired gain ~0): an old false accept. With 4 games per scenario the
CIs are wide; 8+ games per scenario (Ioan's advice for 20 seats) narrows them by ~1/sqrt(2).
