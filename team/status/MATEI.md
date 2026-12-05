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
13:01 — START M3c pricing P2 MPC
13:01 — NOTE M3c P2 = per store, simulate the rest of the game (40 ticks + terminal) for (next-shopping price p0, steady price p): customer split by rating, learned dpc/k, fulfilment + sales-weighted price rating terms; rival zone average price inferred from OUR rating changes (term -> avg = p/(1-term/0.05)); falls back to P1 with no rival, while exploring, empty shelf, or short cash
13:01 — NOTE M3c held-out paired: P2 vs P1 median 1.000/1.001 (zoo/self); A1+P2 vs A1 0.999/1.000. With ratings x5 (rating_delta_scale 0.25): 1.004/1.006 if P2 assumes default, 1.004/1.035 (mean 1.048) if it knows the scale -> myopic P1 is near-optimal under default constants; the rating channel only pays if strong AND known (online scale learning = follow-up)
13:01 — NOTE M3c bug class found: LIQUIDITY TRAP — thin margins + prepaid supply -> cash stuck at cash_buffer, no stock, no revenue for the rest of the game (P2 g180 final 2k vs 103k; baseline seat in g354 too, 5k). P2 cash guard added; A1 working-capital cap keeps teams out of it. Python champion is exposed too -> candidate card (rescue rule)
13:01 — NOTE M3c baseline refactor: virtual tick_price / supply_price / on_observe hooks (parity test still exact); A1 class exposed (auction_analytic.hpp) so pricing/supply variants stack on it via a1_enabled; compare.py --override for hidden-setting sensitivity
13:01 — FIG M3c docs/results/M3c/p2_vs_p1.png MPC pricing vs myopic: held-out median and worst-decile ratios under default and 5x rating sensitivity
13:01 — DONE M3c f42a699
13:01 — SIGNAL POLICY_READY pricing_p2 f42a699 (neutral under default constants; keep for M9 / sensitivity)
13:01 — START M3d pricing P3 RST/PI + Kalman/RLS
13:13 — NOTE M3d P3 = RLS/Kalman (lambda 0.97) on sold/customer = a - b p (uncensored ticks) + Thompson sampling + feedforward optimum rationed to stock + integral fill-ratio loop (f_ref 0.95), RST pole placement K=(1-alpha)/|g|, g=-bC/stock, alpha 0.5; PI baseline fixed K; anti-windup clamp 15%. Design: docs/research/ALGOS_REPORT.md
13:13 — NOTE M3d held-out vs P1: best (RST, no Thompson, baseline supply) 1.000/0.989 (worse tails); RST>PI by ~1%; Thompson -3%; supply sized at P3's own price closes a 2nd loop -> 0.91/0.92. P1 on the exact demand model is near-optimal; control adds lag. Pricing track closed: money is in cash + auction
13:13 — FIG M3d docs/results/M3d/p3_vs_p1.png P3 variants (RST/PI, Thompson, supply coupling) vs P1, held-out median and worst decile
13:14 — DONE M3d 5d31fd6
13:14 — SIGNAL POLICY_READY pricing_p3 5d31fd6 (neutral at best; documented)
13:14 — START B-liquidity: liquidity-trap rescue (MATEI-proposed, from M3c)
13:15 — NOTE B-liquidity mechanism: with ~5k cash plan_supply keeps qty and SHORTENS the contract to fit cash -> d=2 = one delivery for 2 paid ticks = 2x list price ~= selling price -> break-even forever (g354 seat: 150 ticks at ~5k cash, final 5k)
13:15 — NOTE B-liquidity fix cash_shrink_qty (C++ param, default off = parity): keep the longest affordable duration, shrink qty (same cash -> more units, unit cost d/(d-1)). 1200 paired games: trapped baseline games 12 -> 7; held-out median 1.004/1.012, mean 1.12/2.65, p10 0.969/0.963. A1 already avoids the trap (3 -> 2)
13:15 — SIGNAL CANDIDATE baseline {"cash_shrink_qty":true} small plan_supply change for the Python champion (5-line diff in spicebot/strategy/baseline.py plan_supply); evidence docs/results/B-liquidity/rescue.json — X: please turn into a workflow card
13:19 — START M3e supply S2
13:19 — NOTE M3e S1 overhead (200 games): unit cost 1.30x min list (p90 2.0x) = 13% of revenue (21% short games): supplier premium 8.3%, 2-tick contracts 7.6% of spend, 3-4 tick 10.8%, 528 stuck-queue cancels/60 games. LP not needed: each contract wastes exactly 1 paid tick, alignment is cost-neutral -> 2 rules: margin filter (skip deliveries costing > price) + endgame front-loading
13:19 — NOTE M3e held-out: S2 (margin 10% + frontload) vs baseline 1.003/1.013 (mean 1.06/2.84); STACK A1 + rescue + S2 vs baseline 1.125/1.213 (mean 1.21/3.42, p10 0.88); vs A1 +0.3/+0.6%
13:19 — FIG M3e docs/results/M3e/s2_supply.png S2 variants and the stacked candidate, held-out median and worst decile
13:19 — DONE M3e d5e8ca9
13:19 — SIGNAL POLICY_READY baseline/auction_a1 params s2_min_margin, s2_frontload, cash_shrink_qty d5e8ca9
13:19 — SIGNAL CANDIDATE auction_a1 {"cash_shrink_qty":true,"s2_min_margin":0.0,"s2_frontload":true} sim held-out median x1.125/x1.213 vs baseline
13:21 — START M7 self-improvement loop (bots/learn/improve.py, team/goal.json): Optuna TPE 60% -> CMA-ES, paired CRN search games, held-out check every 25, keep-bar 0.1 x 0.05 sqrt(ln N) in ratio units, overfit stop on 3 widening gaps; study m7a running (150 trials, ~1.5 s/trial on 10 cores)
13:21 — SIGNAL NEED cmaes (Optuna CMA-ES sampler; installed locally with uv pip meanwhile) -> please add to bots/pyproject.toml ml group
13:25 — NOTE M7 m7a: 150 trials, no overfit stop; incumbent (trial 60) haircut 0.19, wc_cycles 0.48, s2_min_margin -0.05, stock_buffer 0.30, must_win_cap 0.59, must_win_rounds 6, reserve 36.5k: search median 1.426, held-out 1.367 BUT +2 zero-store (ZP, 1 store/team, baseline field: all teams collide on the same top round)
13:25 — NOTE M7 fix must_win_spread (bid escalated cap on every open round of the final ZP batch): zero-store -6, held-out median 1.366. Fresh 300 seeds (>=5000): vs baseline 1.355/1.459 (p10 0.972/0.956, zero 0/-3, mean net worth 488k vs 368k / 358k vs 264k); vs A1 default 1.212/1.146
13:25 — NOTE M7 lesson: bid much less, keep reserve, stock more. Caveat: sim auction = cap model; live sniping + real rivals must confirm (referee I1)
13:25 — FIG M7 docs/results/M7/m7a.png Optuna search trace (incumbent, held-out checks) and the tuned candidate on 300 fresh games
13:26 — SIGNAL CANDIDATE auction_a1 {"a1_haircut":0.1931735499366078,"a1_wc_cycles":0.47666851302986446,"s2_min_margin":-0.046585569155815076,"stock_buffer_frac":0.29971277193888446,"must_win_cap_frac":0.5907087906861901,"must_win_rounds_left":6,"reserve_cash":36474,"cash_shrink_qty":true,"s2_frontload":true,"must_win_spread":true} evidence docs/results/M7/m7a_confirm.json (sim, fresh seeds: median x1.355 zoo / x1.459 baseline field, p10 0.972/0.956, no extra zero-store) — X: workflow card + real-server referee (cpp:auction_a1:<params>)
13:26 — DONE M7 fd65b91 (loop ready; rerun: uv run python -m learn.improve --tag <t>)
13:39 — NOTE M7 LIVE check (local server, Default map, 2x cpp tuned vs 2x py:baseline, seats swapped, 2 games): cpp mean 296k vs py 288k (+3%), every team paid 3-6 credits for 2 stores. Same setup in the sim: +53%, stores cost 14k (tuned) / 40k (baseline)
13:39 — NOTE M7 => SIM/LIVE AUCTION GAP: sim cap model = rivals bid up to their caps; live snipers bid high+increment at the deadline -> ~2 per store without scarcity/early bidders. Tuned "bid much less" only pays vs proxy-like/early bidders under scarcity; non-auction parts don't regress live. Referee needs a scarce field (e.g. maxStoresPerTeam 3 or a smaller uploaded map) to judge the auction part
13:39 — SIGNAL NEED sim auction realism (X): option for sniper-style clearing (price = min(cap, visible high + inc) when nobody bids early), so M7 can tune against both regimes; evidence docs/results/M7/live_check.json
13:45 — NOTE M7 sniper-regime emulation: policy "sniper" wraps any policy (interested -> random bid 1..8) + compare.py --regime cap|sniper|mixed. Validated vs live: same 4-team Default setup = +2.7% in sim vs +3.0% live, ~5 credits/store (live 2-3)
13:45 — NOTE M7 robustness (held-out, 300 games, median vs baseline): max-bid 1.32/1.43, snipers 1.005/1.009, mixed (go+aggressive bid early, rest snipe) 1.012 for the FULLY TUNED candidate; it is never worse than the safe subset (1.05/1.08, 1.003/1.009, 1.007) or haircuts 0.5/0.35 in any regime; no extra zero-store anywhere
13:45 — SIGNAL CANDIDATE auction_a1 {"a1_haircut":0.1931735499366078,"a1_wc_cycles":0.47666851302986446,"s2_min_margin":-0.046585569155815076,"stock_buffer_frac":0.29971277193888446,"must_win_cap_frac":0.5907087906861901,"must_win_rounds_left":6,"reserve_cash":36474,"cash_shrink_qty":true,"s2_frontload":true,"must_win_spread":true} (replaces the M7 candidate above: same params) — robust across auction regimes, evidence docs/results/M7/robust_regimes.json; fallback = safe subset on baseline (same file). Referee: also run one scarce field (maxStoresPerTeam 3) to exercise the auction part live
13:45 — FIG M7 docs/results/M7/robust_regimes.png median ratio vs baseline per candidate under max-bid / sniper / mixed auctions
13:51 — START M4 surrogates (own engine data while SIGNAL SHARDS is pending): bots/learn/datagen.py (6000 games, 143k store rows, 672k store-tick rows in ~11 s) + bots/learn/surrogate.py
13:51 — NOTE M4 held-out (split by map seed): store profit from auction-time observables R2 0.03-0.045 (XGB agrees 0.78); +game length 0.59; +all hidden 0.75 -> game length is the big unknown. Profit PER TICK observable R2 0.25, calibrated (A3 = that x planned T). Price quantiles coverage 0.12/0.50/0.86 (P(win|bid) usable). Next-tick sales GBDT 0.94 vs exact formula 0.99999 -> keep formula
13:51 — FIG M4 docs/results/M4/surrogates.png held-out R2 per target, profit-per-tick calibration, price-quantile coverage
13:51 — DONE M4 39d5bdc
14:10 — DONE B4 47fe71d (rival zoo = M2)
14:10 — START M3b auction A2 Monte Carlo
14:10 — NOTE M3b A2 = 8 paired engine rollouts/store (run_game inside the policy, ForcedOwner players, ownership by closed rounds + scarcity q, hidden settings + game length from the prior, CRN), 30% quantile of profit/tick gain x (T-2) x 0.5 + working-capital cap. ~1 s per 8-team game with 2 A2 teams
14:10 — NOTE M3b held-out: vs baseline 1.157/1.405; vs A1 default 1.120/1.098; vs TUNED A1 (same non-auction params) 0.973/1.011 (haircut 0.3: 0.995/1.030), worse tails -> its gain is lower bids; rollouts over the prior know no more than A1. Kept for M6 stacking
14:10 — FIG M3b docs/results/M3b/a2.png A2 vs baseline / A1 / tuned A1, held-out median and worst decile
14:10 — DONE M3b 3ad3d1a
14:10 — SIGNAL POLICY_READY auction_a2 3ad3d1a
14:10 — START M5 GBDT -> C++ (A3)
14:13 — CLAIM B9
14:13 — NOTE M5 exporter bots/learn/export_gbdt.py: LightGBM JSON dump -> flat C++ arrays (engine/policies/gbdt_models.cpp, generated, no runtime dep, no m2cgen/treelite needed); compact 150x15 trees (R2 0.30 > 0.25 of the big model); doctest vs LightGBM: max rel error 0, 0.79 us/call
14:13 — NOTE M5 A3 (auction_a3) = GBDT profit/tick x (T-2) x haircut + wc cap, A1 fallback without topology. Held-out: vs baseline 1.089/1.213; vs A1 0.992/0.995; vs tuned A1 with tuned params best 0.991/1.000 (haircut 0.2) -> ties: bid level, not valuation accuracy, moves the score
14:13 — FIG M5 docs/results/M5/a3.png A3 vs baseline / A1 / tuned A1 at three haircuts
14:13 — DONE M5 ea93fc9
14:13 — DONE B9 ea93fc9
14:13 — SIGNAL GBDT_EXPORT_READY engine/policies/gbdt.hpp (+ gbdt_models.cpp generated by bots/learn/export_gbdt.py)
14:13 — SIGNAL POLICY_READY auction_a3 ea93fc9
14:13 — START M6 stacking
14:19 — NOTE M6 data: 1200 games, 2 valuation_probe seats (play tuned A1, record raw A1/A2/A3 values per store), 4724 owned stores, target realized profit/tick, 1436 held-out (game seed split)
14:19 — NOTE M6 held-out R2 / Spearman: A1 0.37/0.57 (best, in every scarcity band), A2 mean 0.27/0.50, A2 q30 0.10/0.35, A3 0.29/0.52, meta all signals 0.32/0.56, meta + context 0.31/0.55 -> stacking adds nothing; no stacked policy built. Valuation is not the bottleneck, bid level is
14:19 — FIG M6 docs/results/M6/stack.png R2 and rank correlation of each valuation vs the meta-models; by scarcity
14:19 — DONE M6 6b7eaf1
14:49 — NOTE integration: ioan/opponent-league (20137a9) merges cleanly onto main @c74f617 (local test merge only, not pushed — Ioan's branch): 73 pytest + 13 ctest green on Linux
14:49 — NOTE league-baseline report "2 silent C++ deaths at tick 1" (hidden-70, parallel-60): NOT reproduced here — 3 local games of those exact scenarios (cpp:baseline hold_price vs py champion), 6 C++ seats, all traded 60-70 ticks, 0 errors in logs; C++ placed 1st/2nd/4th. Suspect the evaluator machine or the cpp@<ref> snapshot build (snapshot_cpp: fresh cmake in a worktree, Windows/MinGW?). Ioan/X: please attach Team_*.log + bot-*.jsonl of runs/*parallel-60-g? / *hidden-70-g? where the cpp seat ended at ~100k
14:52 — START M8 NN arm (bots/nn/bench.py)
14:52 — NOTE M8 next-tick sales from 8 ticks of history, 166k train / 74k held-out windows (map-seed split): MAE CfC 2.26 < LightGBM 2.42 ~ GRU 2.45 < MLP 2.52 < LIF SNN 3.39 < ESN 6.24; exact formula with true dpc/k 0.039 (bot uses it with online-learned dpc/k). Latency: GBDT ~1 us (C++), MLP 36 us, GRU 213, CfC 945, SNN 1133 (Python, batch 1). Adoption: none (60x worse than the exact model). SNN on bid trains needs live auction logs
14:52 — SIGNAL NEED torch (CPU), ncps, snntorch in a new "nn" dependency group (installed locally with uv pip meanwhile)
14:52 — FIG M8 docs/results/M8/nn_bench.png MAE and latency per model vs the exact-formula ceiling
14:53 — DONE M8 9c1cc79
14:53 — START M9 ALGO_DECISIONS
14:55 — NOTE M9 latency C++ Release (median/p99 us): bid 1.4/4.8 baseline, 1.5/5.1 A1, 4.3/19 A3, 32765/49879 A2; tick 4.8/58 (p99 = estimator re-fit), P2 69/166, learners off 3.8/5.2. Combo B (A with learn off) 1.147/1.299, p10 0.70/0.84 -> learners worth ~15%
14:55 — NOTE M9 team/ALGO_DECISIONS.md filled: per-decision tables + 3 combos for the humans to tick: A best (A1 tuned + P1 + S1+rescue+S2, 1.355/1.459 max-bid, never worse elsewhere), B fastest (A, learners off; not advised), C lowest risk (champion auction + rescue + S2, 1.048/1.083, only combo with p10 >= 0.97)
14:55 — FIG M9 docs/results/M9/behaviour.png A1 value vs realized store value; P1/P2/P3 price paths; S1 vs S2 shelf stock into the endgame
14:55 — DONE M9 2359118 — humans: tick a combo in team/ALGO_DECISIONS.md §6
15:55 — NOTE queue 1 empty -> wrote team/MATEI_TASKS_2.md (referee verdicts, C++ tick-1 death, game length at auction time, rating-scale learner, SNN on live bid trains, re-tune on sniper sim, B5/B8/B10). Referee for combos A/C (+scarce-50) running locally on :8081
16:31 — NOTE REFEREE (Ioan's league, local Java server, 4 scenarios x 4 games, seats rotated; scarce-50 = 8 teams x 3 stores on 24): combo A (cpp auction_a1 tuned + rescue + S2 + guard) ACCEPT +12.36% (default 1.068, hidden-70 1.087, parallel-60 1.241, scarce 1.100); combo C (cpp baseline + same non-auction changes) ACCEPT +10.61% (1.041, 1.171, 1.119, 1.093). 0 errors, 0 zero-store, 0 C++ deaths in 32 C++ seat-games. Reports: docs/results/referee/
16:31 — NOTE REFEREE A vs C within noise (A/A noise +-11%/scenario at 4 games): live the gain comes from the shared non-auction parts; A's low bids matter only with early/proxy bidders (sim). Both C++ -> the tick-1 death is not systemic on Linux
16:31 — SIGNAL CANDIDATE combo A (or C) referee-ACCEPTED: params in docs/results/referee/comboA-*.json / comboC-*.json — humans tick team/ALGO_DECISIONS.md §6; X/Ioan: champion switch through the workflow (ADR-1 cutover = C++ replaces Python only after referee acceptance: done for both)
16:32 — NOTE game length at auction time: not readable by players (POST /contracts checks PLAYING before the duration cap; playingTicks only in admin DTOs). Carry-over from round 1 tested in sim: told T = 0.983/1.000 (max-bid), 1.000 (snipers); re-tuned haircut best +0.2%/+3% with worse p10 -> T is a common multiplier of all store values (ranking unchanged). Recommendation: keep prior + probe, don't pass playing_ticks between rounds. docs/results/game-length/known_T.json
16:54 — WRAP-UP MATEI session 1 (2026-12-04). Done: M1 M2 M3a M3b M3c M3d M3e M4 M5 M6 M7 M8 M9, B4, B9, liquidity rescue, auction-regime emulation (sniper wrapper), real-server referee of combos A/C, game-length study
16:54 — WRAP-UP final numbers: REFEREE (real server) combo A ACCEPT +12.4%, combo C ACCEPT +10.6% (0 errors, 0 zero-store, 0 C++ deaths in 32 C++ seat-games). Sim held-out vs champion: A x1.36/x1.46 (max-bid), x1.005-1.012 (snipers/mixed); C x1.05/x1.08, p10 0.98. C++ baseline = Python champion (36k sim + live decisions, 0 mismatches). Pricing P2/P3 neutral; A2/A3/stacking tie A1; NN: CfC best learned (-6% MAE vs GBDT) but exact formula 60x better; game length at auction: unreadable and not useful
16:54 — WRAP-UP running jobs: none (no servers, no studies). Local-only: branch integrate/ioan-league (Ioan's league merged, unpushed), graphify-out/ (code graph), data/m4 + data/m6 (datasets, git-ignored), torch/ncps/snntorch/cmaes installed in bots/.venv via uv pip
16:54 — WRAP-UP open for humans: tick combo A or C in team/ALGO_DECISIONS.md §6 (then X/Ioan switch the champion via the workflow); Ioan: merge ioan/opponent-league (clean on main), send logs of the Windows C++ tick-1 deaths; X: add cmaes + torch/ncps/snntorch dep groups, sniper-style sim auction, workflow card for the cash rescue in the Python bot
16:54 — WRAP-UP next session: team/MATEI_TASKS_2.md (start-of-day commands for this Linux box; queue: champion-switch support + live verification + preflight, C++ death logs, rating-sensitivity learner, SNN on live bid trains, re-tune on sniper sim, B5/B8/B10)
16:55 — NOTE after Ioan's merge (PR #1, 9cc8904): main green here (76 pytest, 13 ctest); his parity-test tolerance 1e-9 for learned dpc/k (Windows CI 1e-14 diff) is fine — decisions still compared exactly. C++ tick-1 crash hypotheses for tomorrow (TSan on the runtime's sniper/main thread map rebuild; obs size guards in policies) in team/MATEI_TASKS_2.md item 2
20:57 — ACK Ioan SIGNAL 19:04/19:15 (R1-R3: SEQUENTIAL only, 2 stores/team, final 20 teams x 40 stores, ~500 ticks): my M3-M9 / M7 / referee-combo results were sampled from the old prior (8 teams, 40% ZONE_PARALLEL, up to 3 stores) -> direction only. The decision they drove (champion = combo A) has since been re-checked on final-like batches by X (LOOP2-4: 20 teams, 500 ticks, 2,000 paired games/field, gates; A+2 > A in every auction style) -> no decision rests on the old prior alone. must_win_spread / ZP paths = dead code under R1
20:57 — NOTE my sim tools (compare/improve/datagen/stack/zoo_eval) still play 8-team fields + the 24-store Default map every 4th game -> to move to 20 seats on 40-store maps next session (team/MATEI_TASKS_2.md item 2). X's crash fix (7afbe49) closes my tick-1 crash item; branch integrate/ioan-league obsolete (PR #1 merged)
20:57 — NOTE team/MATEI_TASKS_2.md rewritten for the post-switch state (champion A in C++, rules R1-R3, A+2 referee pending, final-like tooling, M10 optional)
10:00 — START item 1 Linux check of the competition bot (Arch): rebuild engine/bot/server, ctest, pytest, 20-seat final20 match, preflight, TLS path
10:30 — DONE item 1 Linux check (Arch): ctest 14/14, pytest 97, 20-seat final20-s1 match 500 ticks (2 x champion + 12 zoo + 6 cpp baseline) 0 errors / 0 crashes / topology true in LOBBY; HTTPS via run-champion.sh -> tls_tunnel.py -> self-signed TLS front: LOBBY -> FINISHED rank 1, 0 errors; arena.preflight ALL GREEN on http and https. docs/results/linux-check/README.md
10:30 — NOTE 20-seat match: champion seats ranked 9/11 behind all 6 cpp baselines — cause = rating death spiral (our store shares a zone with zoo_undercut @25 vs our 43 -> zone price term -0.005..-0.01/tick with a full shelf, rating 2.96 -> 0.5); a baseline seat hit the same. Shared P1 pricing weakness, one game = direction only; feeds item 3 (pricing vs undercutters, guard from our own visible rating)
10:40 — DONE item 2 referee rule (bots/arena/evaluate.py + tests/test_evaluate_rule.py, 7 tests): rule "paired" = per-game ratio cand/champ in the SAME game, bootstrap CI over games, scenario veto only if CI upper < 0.97, ACCEPT needs gain >= 2 % AND pooled CI > 0; both rules always reported; --rescore re-decides old JSON reports without games. Re-decided all stored reports: A/A REJECT -> INCONCLUSIVE, A-disc/A+2 REJECT -> INCONCLUSIVE, combo A/C/I1 ACCEPT kept, C001 ACCEPT -> INCONCLUSIVE. docs/results/referee-rule/README.md
10:40 — SIGNAL HUMANS (ADR-level): approve switching evaluate's DEFAULT_RULE "median" -> "paired" (one-line change in bots/arena/evaluate.py; until then use --rule paired explicitly). Evidence: docs/results/referee-rule/README.md
