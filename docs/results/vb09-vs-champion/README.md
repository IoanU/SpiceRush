# VB-09 (value_bidder_afford) vs the current champion — 20,000 paired sim games (2026-12-06)

Two runs, both paired (same map, hidden settings, seats and seed; once with the champion in the subject seats, once with VB-09).
Engine built from main a621e65. Scripts: `run.py` (in-sample), `heldout.py` (held-out). Raw: `run.txt/results.json`, `heldout.txt/heldout.json`.

## 1. In-sample (Ioan's confirm harness; opponents = the GA's own rival pool) — 10,000 games
| Scenario | games | VB-09 vs champion | better | p10 | zero-store seats VB-09 / champion |
|---|---|---|---|---|---|
| 20/40, 500 ticks | 3000 | x2.048 [2.028, 2.069] | 100 % | 1.470 | 0 / 0 |
| 12/24, 500 ticks | 2000 | x1.848 | 97 % | 1.220 | 0 / 0 |
| 300 ticks | 1000 | x1.903 | 100 % | 1.386 | 0 / 0 |
| 600 ticks | 1000 | x2.526 | 100 % | 1.783 | 0 / 0 |
| starting cash 40k | 1000 | x4.039 | 100 % | 2.356 | 0 / 253 |
| self-play (8 copies) | 1000 | x1.220 | 75 % | 0.840 | 0 / 0 |
| cheap field | 1000 | x1.323 | 90 % | 1.001 | 0 / 0 |
**Caveat: these opponents are the ones VB-09 was tuned against (ga.RIVALS), cap auction model -> optimistic.**

## 2. HELD-OUT (nothing used for tuning: unseen opponent fields, seeds 50M+, sampled hidden settings, ascending/sniper auction model) — 10,000 games
| Field (regime) | games | median VB-09 / champion [95 % CI] | better | p10 | zero-store seats VB-09 / champion |
|---|---|---|---|---|---|
| zoo (sniper) | 1500 | x1.250 [1.221, 1.274] | 79 % | 0.884 | 0 / 0 |
| mix (sniper) | 1500 | x1.253 [1.233, 1.268] | 80 % | 0.880 | 0 / 0 |
| smart18 snipers (sniper) | 1500 | x1.254 [1.241, 1.274] | 84 % | 0.928 | **20** / 0 |
| self = 18 baselines (sniper) | 1500 | x1.187 [1.174, 1.208] | 75 % | 0.868 | 0 / 0 |
| zoo / mix / smart18 / self (mixed regime) | 4 x 250 | x1.209 / 1.243 / 1.194 / 1.213 | 78-81 % | 0.86-0.92 | 2 / 0 |
| **arms race: 16 rivals = VB-09** | 1500 | **x1.016 [0.984, 1.044]** (geo x0.964) | 51 % | 0.527 | **1485 of 6000 (25 %)** / 0 |
| **arms race: high payers** (VB-09/VB-07/value bidders/champion_matei/colleagues) | 1500 | x1.132 [1.112, 1.163] | 65 % | 0.740 | **681 of 6000 (11 %)** / 0 |

## Verdict
- VB-09 is better than the champion against every field we have today: **x1.19-1.25 held out** (not x2; the x2 is in-sample).
- **Risk: when the other teams also bid big (as the trial winners did: 80-92k of 100k), VB-09 ends with NO store in 11-25 % of seats = disqualified.** The champion never did in the same games.
- Recommendation: **do not switch to VB-09 as it is.** Fix the zero-store failure first (VB-10: a never-DNQ guard that works against high payers), then switch. If a decision is forced before that, VB-09 beats the champion vs today's fields, but carries the DNQ risk above.

## 3. Same held-out test for VB-11 (`value_bidder_dnq`, Ioan's fix: first_pick_top 12) — 10,000 games
`HELDOUT_CAND=value_bidder_dnq python heldout.py` -> `heldout_vb11.txt`, `heldout_value_bidder_dnq.json` (the "0-store VB-09" column there = the candidate).
| Field (regime) | median VB-11 / champion [95 % CI] | better | p10 | zero-store seats VB-11 / champion (VB-09 had) |
|---|---|---|---|---|
| zoo / mix / smart18 / self (sniper, 1500 each) | x1.224 / x1.215 / x1.190 / x1.175 | 74-85 % | 0.86-0.95 | 0 / 0 (VB-09: 0 / 0 / 20 / 0) |
| zoo / mix / smart18 / self (mixed, 250 each) | x1.199 / x1.235 / x1.190 / x1.176 | 75-83 % | 0.86-0.94 | 0 / 0 |
| **arms race: 16 rivals = VB-09** | **x1.163 [1.144, 1.189]** | 68 % | 0.751 | **40 of 6000 (0.7 %)** / 0 (VB-09: 1485) |
| **arms race: high payers** | **x1.195 [1.175, 1.223]** | 73 % | 0.838 | **19 of 6000 (0.3 %)** / 0 (VB-09: 681) |

**Verdict (VB-11):** better than the champion in every held-out field (x1.16-1.24), including the arms races where VB-09 failed.
The zero-store risk drops ~35x (1485 -> 40, 681 -> 19) but is not 0 (the champion has 0). Recommendation: **VB-11 can replace the
champion** (the team's call, plus a real-server check when possible); the remaining 0.3-0.7 % DNQ seats against high payers are the
next fix.
