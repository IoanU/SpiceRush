# MATEI status (append-only, newest at the bottom)

Format: `HH:MM — done / next / SIGNAL ... / CLAIM B<n> / DONE B<n> <commit>`

11:40 — START M1 C++ baseline port + online learners (Linux box: g++ 16 + Ninja, ctest/pytest green)
12:12 — PROGRESS M1 90 C++ baseline port + learners (dpc/k, penalty, horizon) + "record" policy; parity replay through the real Python strategy
12:12 — NOTE M1 parity: 36k decisions over 95 random engine games (dpc 1-2.2, k 2-4, penalty 10-50%, 30-150 ticks, 1-3 stores, SEQ+ZP): 0 mismatches in caps/prices/orders/cancels; learned dpc/k/penalty/T bit-identical
12:12 — NOTE M1 speed (1 thread, Default map, 8 teams, incl. JSON/ctypes): baseline x8 166 games/s (learning off: 750; fixed x8: 9k). Estimator re-fit each tick while unconfident = ~50% of time; exact early-exit bound gave 7x
12:12 — NOTE M1 finding (Python champion too): if true dpc > prior 1.5 the bot sells out every tick -> all sales obs censored -> estimator keeps the prior -> under-orders all game (dpc 1.8 game: stuck at 1.5). Fix to test behind a param: censored lower bound on dpc + larger buffer after stock-outs
12:12 — FIG M1 docs/results/M1/learning_convergence.png learned / true dpc, k, game length per tick (3 hidden settings); dpc 1.8 case never learns (censoring)
12:13 — DONE M1 79783e6
12:13 — SIGNAL BASELINE_PORT_READY 79783e6 make_policy("baseline", params_json) = Python BaselineParams keys (+ learn, prior_*, playing_ticks); "record" wraps any policy -> JSONL obs+decisions
12:13 — NOTE M1 for X2: live runtime should feed AuctionObs.rounds_left = rounds still to close EXCLUDING the open one (as the engine does); policy adds 1 like spicebot. Linux: all 9 ctest suites + 68 pytest green (first local Linux build of X1/X2)
12:13 — START M2 rival zoo
12:16 — CLAIM B4
12:16 — NOTE M2 zoo: zoo_aggressive (full value, escalates with 0 stores), zoo_passive (1 store at 15%), zoo_undercut (0.4 R), zoo_premium (0.85 R), zoo_go (naive.go as run in arena), zoo_random (seeded, legal); presets accept baseline params JSON
12:16 — NOTE M2 800 mixed games (generated+Default, sampled settings): baseline mean 360k / median 269k / p10 81k, rank 2.78; zoo_passive mean 310k but p10 116k (rank 2.74) and 6.4% no-store; aggressive p10 2k (overpays); undercut ~bankrupt; go 97% no store
12:16 — NOTE M2 lead for M7: baseline's worst decile is worse than a 1-store 15% bidder -> it overpays for the 2nd store; tune value_haircut / per-slot marginal value (never-DNQ guard kept)
12:16 — FIG M2 docs/results/M2/zoo_scores.png net worth by policy in a mixed 8-team field, 800 games (p10-p90)
12:17 — DONE M2 47fe71d
12:17 — SIGNAL POLICY_READY zoo_aggressive,zoo_passive,zoo_undercut,zoo_premium,zoo_go,zoo_random 47fe71d
12:17 — START M3a auction A1 analytic + portfolio + scarcity
12:27 — NOTE M1 LIVE (X2 runtime + real Java server): first run cpp vs py decisions differed on 42-48/49 ticks -> bug in my port: map cache keyed by pointer, but the runtime rebuilds the SAME MapSpec in place as zones arrive -> stale empty topology. Fixed (content hash) + regression doctest
12:27 — NOTE M1 LIVE after fix: cpp:record(baseline) x2 vs py:baseline x2: 531 auction calls + 98 ticks, 0 mismatches vs the Python strategy on the live obs; learned dpc 1.502/1.507 k 2.999/2.994 (truth 1.5/3.0); scores cpp 375k/355k, py 282k/225k (1 game)
12:27 — NOTE for X: record policy now re-writes the map whenever it changes; "cpp:record:{inner,path}" seat = live obs capture usable for X5 parity
12:48 — NOTE M3a A1 = analytic value per zone: marginal customers with portfolio overlap (stores we own in the zone), expected rivals from closed rounds + scarcity q = slots/remaining stores, shelf cap, x (T-2) x haircut; NEVER bids into the store's working capital (units x unit cost x contract cap)
12:48 — NOTE M3a paired CRN vs baseline, 600 games/field, held-out: median 1.12 (zoo) / 1.18 (baseline field); p10 0.83/0.87 (fails the 0.97 bar: store-luck variance); zero-store games: none extra. Ablation: no working-capital cap 1.03/1.12; haircut 0.35 1.18/1.33 (p10 0.94/0.91); haircut 0.7 0.96/0.96
12:48 — NOTE M3a root cause of baseline tails: value >> cash -> bids all spendable (80k), winner pays it, can't fund supply (game 197: final 2k). Also: never-DNQ guard silent in the final ZONE_PARALLEL batch (rounds_left counts the open batch) -> param must_win_batch_aware (A1 default on; Python bot has the same gap -> card)
12:48 — NOTE M3a tool: bots/learn/compare.py = paired CRN evaluator (zoo + self fields, search/held-out split, referee-rule metrics) for M7
12:48 — FIG M3a docs/results/M3a/a1_vs_baseline.png A1 and variants vs baseline: held-out median and worst-decile ratios (600 paired games per field)
12:49 — DONE M3a 791118c
12:49 — SIGNAL POLICY_READY auction_a1 791118c (params: baseline keys + a1_haircut, a1_wait, a1_wc_cycles)
12:49 — SIGNAL CANDIDATE auction_a1 {} median x1.12-1.18 held-out sim, p10 0.83-0.87 (fails 0.97) -> referee I1 should judge; haircut 0.35 stronger, goes to M7
