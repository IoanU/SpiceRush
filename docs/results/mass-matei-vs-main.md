# Mass sim: matei champion vs main champion (2026-12-05 18:00)

`learn.compare` (paired common random numbers, final shape: 20 seats on 40-store generated maps, 2 subject seats,
fields zoo / self / mix), regime `cap` = the ascending-auction outcome (every bot climbs to its cap, the winner pays
the runner-up's cap + 1). Candidate = `workflow/champion.json` on matei (2541332: no fixed playing_ticks / prior 200,
a1_wc_ticks 2.4, first_pick_top 8, selection + fallbacks + opportunistic cap); base = champion on origin/main
(playing_ticks 500 fixed, a1_wc_ticks 2.4). Median ratio of our seats' score, search / held-out split by seed.

| game length | games | zoo | self | mix | p10 | extra zero-store |
|---|---|---|---|---|---|---|
| sampled 450-550 | 3 000 | 1.33 / 1.31 | 1.32 / 1.31 | 1.30 / 1.29 | 0.87-1.02 | 0 |
| 400 | 900 | 1.36 / 1.23 | 1.28 / 1.28 | 1.30 / 1.24 | 0.85-1.04 | 0 |
| 600 | 900 | 1.63 / 1.49 | 1.53 / 1.56 | 1.58 / 1.46 | 1.02-1.24 | 0 |
| 800 | 900 | 2.31 / 2.09 | 2.03 / 2.08 | 2.17 / 1.98 | 1.45-1.64 | 0 |

Above 500 the fixed-length champion stops supplying after tick 500 (hence x1.5-2.3). The sim does not model the
live timing (one last-second shot, jump, floors): those need real-server games.
