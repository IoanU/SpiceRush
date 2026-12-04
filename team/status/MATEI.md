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
