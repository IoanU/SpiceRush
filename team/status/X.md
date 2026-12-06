# X status (append-only, newest at the bottom)

Format: `HH:MM — done / next / SIGNAL ... / CLAIM B<n> / DONE B<n> <commit>`

13:16 — DONE P0 8588757 plan, ADRs, workflow decisions
13:17 — START X1 C++ engine core (agent, worktree)
13:17 — START X2 C++ live bot runtime (agent, worktree)
13:29 — START X4 Las Vegas map generator + Monte Carlo priors (main session)
13:31 — NOTE X4 2000 maps (6-20 players) generated+validated in <0.5 s; 8 players -> 24 stores, 6-9 zones, mean pop ~2700, capacity ~5k/tick (Default map 5 027)
13:31 — DONE X4 20f5628
13:33 — PROGRESS X1 90 engine core + default map + C ABI v2 (spice_run_one, spice_eval) + doctest + parity tests green
13:33 — NOTE X1 api.hpp additive: GameSettings.bid_increment=1, snipe_prob=0, min_bid=1, max_bid=1e6 (auction model: winner pays min(cap, 2nd cap+inc), losers' bids = their caps, fallback by bid desc)
13:33 — NOTE X1 parity: refund/allocation/max_duration/shop+ratings (400 random scenarios, bit-exact) + 30-tick 3-team scripted game replayed in Python via econ = equal scores and per-tick rows
13:33 — NOTE X1 throughput 1 thread Default map 50 ticks: fixed x8 11-21k games/s (load-dependent), test trader x8 3.2-5.4k games/s
13:36 — DONE X1 5038df8
13:36 — SIGNAL ENGINE_READY 5038df8 ~12k-21k games/s (1 thread, Default map, 8x fixed, 50 ticks)
13:38 — NOTE X1 left: Linux g++ build only CI-checked (no local Linux); real-server replay parity is X5; sim auction is a cap model (not the live 250ms poll); sequential order = seeded shuffle
13:41 — PROGRESS X2 85 spicebot_cpp built: REST client (int JSON, 429/Retry-After, uncertain writes), SSE reader + resync, world state, obs mapping, sniper thread, JSONL recorder; reviewed + merged 8139055
13:41 — NOTE X2 tests: 5 doctest suites (json, sse, rest, clock offset, obs mapping), no network; left: smoke match vs real Java server (needs scripts/setup-tools.sh), cpp: arena spec via a workflow card
13:43 — FIG X4 docs/results/X4/maps.png Default map vs three generated maps (same generator rules as the organizers)
13:43 — FIG X4 docs/results/X4/distributions.png 2 000 generated maps: population, zones, supply and stores-per-zone vs Default
13:43 — FIG X1 docs/results/X1/engine.png Engine speed (up to 2,224 games/s on 1 thread via Python) and a sanity check of final scores
13:47 — NOTE X7 dashboard /map: traced C++ game replayed on the real map (player-console assets + desert theme, deck fonts/colours), per-tick store numbers, team revenue, suppliers, settings; real policies plug in via /api/replay?policies=
14:13 — FIG X4 docs/results/X4/maps.png Default map vs three generated maps (same generator rules as the organizers)
14:13 — FIG X4 docs/results/X4/distributions.png 2 000 generated maps: population, zones, supply and stores-per-zone vs Default
14:13 — FIG X1 docs/results/X1/engine.png Why a C++ copy of the game: one game 0.17 ms vs 25 s on the server; 100k games in 17 s instead of 29 days
14:13 — NOTE X2 smoke match on the real Java server (runs/20261204-135613-smoke-cpp): cpp:fixed vs 3x py:baseline, 30/30 ticks, 0 errors, contract-cap probe OK (3 ticks), won 1 store for 4 (bids 2 then 4, last one 33 ms before close), decide < 1 us (placeholder policy); flight record readable by arena.analyze; flat score = placeholder never orders (real strategy = M1)
14:13 — NOTE X2 sniper clock offset on localhost (true ~0): C++ estimates 7 ms, Python champion 47–480 ms across rounds -> check Python sniper offset estimate (may bid early/late in live rounds)
14:13 — FIG X2 docs/results/X2/charts.json Smoke match on the real server: scores, ticks seen, errors
14:13 — PROGRESS X2 95 bots/arena: seat spec cpp[:policy[:json]]; arena.analyze now lists sniper bids (py + cpp)
14:13 — SIGNAL LIVE_BOT_READY 7af9026 runtime validated live with the placeholder policy; MATEI: plug M1 baseline via make_policy and run arena.match --bots cpp:baseline py:baseline
14:13 — NOTE X4 audit: generator never rejects (0/12,000 maps, 2–40 players; generate_map_stats op); naive random assignment needs 3.5 draws at 8p, ~2,400 at 40p
14:13 — NOTE X4 bug fixed: two-zone shelves were summed over both zones (93% above the Default max 440, median 620); now averaged (median 310, p95 430, like Default) + regression doctest
14:13 — NOTE X1 audit: default map == organizers' YAML (24 stores, 8 zones, 7 suppliers, memberships, populations, prices); engine defaults == GameProperties; native throughput 8.5–9k games/s with 8 trading teams (29k placeholder), via Python ~2.2k
14:13 — DONE B1 5038df8 manual worked examples (rating 3.013889/2.981778, refunds 1200/800/400, allocation 3/4) already doctested in test_engine_core
14:13 — NOTE P0 audit: MATEI's scripts/env.sh rewrite (87f5592) dropped SPICERUSH_TOOLS_ROOT + worktree lookup -> run-server.sh/agent-setup.sh failed under set -u in worktrees (workflow loop); fixed, zsh support kept
14:13 — FIG X1 docs/results/X1/charts.json Engine speed vs the official server, parity, tests
14:13 — FIG X4 docs/results/X4/charts.json Las Vegas vs naive generator, Monte Carlo priors (animated)
14:19 — NOTE X2 fixed rounds_left in live obs (excluded open round, per MATEI's M1 note): must-win guard fired one round late live
14:19 — NOTE X2 live cpp:baseline (M1 inside X2) vs py:baseline, 2 games on the real server, seats swapped: 0 errors; C++ avg 161k vs Python avg 131k — too few games to call, referee I1 decides
14:19 — DONE X2 faa97d3
19:17 — NOTE organizer answers (Discord) -> team/ORGANIZER_FACTS.md: ~500 ticks, 2 s ticks, SEQUENTIAL, exactly 40 outposts, max 2/team, 3 different maps, rival prices hidden
19:17 — NOTE game-length prior 50 vs 500 (final-like sim, 24 games): prior 500 loses (mean 0.94M vs 1.70M, 1.1 vs 2.0 stores) -> cash binds, keep prior 50 + probe (confirms MATEI 16:32)
19:17 — NOTE final-like field (bots/learn/final_field.py: 20 teams, 39 stores, 2/team, SEQ, 500 ticks, 5 zoo seats): A x1.046 median vs champion, C x0.975 (200 games); price_discount sweep at 500 ticks: 2 -> 1.145, 4 -> 1.232, 6 -> 1.207, 9 -> 1.215; premium (-2/-5) 0.933/0.699; at 50 ticks every discount < plain A
19:17 — NOTE NEW param price_discount_long (+ long_game_ticks=300, C++ only, default off): fresh seeds (OFF=50000, 300 games) A+price_discount_long=4: 500 ticks median 1.107 vs A 1.021 (p10 0.752 vs 0.697); 50 ticks unchanged (1.325 vs 1.335). Sim only -> needs the real-server referee
19:30 — NOTE LOOP strict loop (bots/learn/loop_final.py, final-like field): 27 hypotheses, 1 accepted (max_supplier_premium=6: +2.7%% median OFF=50000, weak on OFF=90000 +1.9%%). A+ = A + price_discount_long=4 + max_supplier_premium=6 -> OFF=90000 500t 1.208/p10 0.774 (A 1.047/0.691), 150t 1.151, 50t 1.334. Rejected: haircut 0.14 (tail), wc 1.0 (seed overfit), hold price, waiting, reserve/buffer changes. Log docs/results/LOOP/
19:30 — DONE champion switch: humans chose combo A -> workflow/champion.json runtime cpp, strategy auction_a1, params = referee-accepted comboA (docs/results/referee/comboA-20261204-180900-a3885aa0.md, +12.36%); arena.evaluate builds cpp@ specs from champion.runtime; run-champion.sh runs spicebot_cpp
19:30 — DONE run-champion.sh supervisor: restarts the bot after abnormal exits (2 s backoff, max 50; stops on 0 / 2 bad key / 64 usage), RESTART=0 disables; tested vs an unreachable server
19:30 — NOTE soak (C++ only, 4 seats/game, 15 ticks, cpp:baseline + cpp@HEAD:baseline): 44+ seats, 0 crashes so far
19:36 — NOTE X4 sample_settings: playing_ticks prior now includes 300/400/500/500/600 (organizers ~500); test bound 600
19:36 — NOTE soak done: 64 C++ seats (cpp:baseline + cpp@HEAD), 0 crashes; crash forensics stays on for the referee/competition
19:39 — DONE X3 batch runner 68f4854: spice_run_batch (ABI 3) + `spicesim batch config.json out_dir`; game g = seed0+g / map_seed0+g / settings sampled from seed0+g (common random numbers, identical bytes for 1 vs 4 threads); resumable 1k-game CSV shards + manifest.json (different config refused); sim.engine.run_batch, sim.load (load_rows / load_shards / relative_to); doctest + pytest green (ctest 14/14, pytest 82/82)
19:39 — NOTE X3 throughput (20-thread laptop): final-like 500 ticks / 20 teams / 39-42 stores: 2.9 games/s on 1 thread -> 33.8 on 20 (11.8x); short Default 50 ticks / 8 teams: 92 -> 832 games/s. Under load from other runs a re-measure gave 1.5 -> 17 and 45 -> 413, so absolute speed varies ~2x; 100k final-like games = ~1-2 h
19:39 — FIG docs/results/X3/throughput.png
19:39 — NOTE X3 data/x3/final-5k (git-ignored, local): 5,000 final-like games, 100k rows, 28 games/s; per-game median score / champion(baseline) median: A 1.083, C 1.001; zoo_aggressive 0.93, passive 0.54, premium 0.35, go 0.07, random 0.03, undercut 0.00
19:39 — SIGNAL SHARDS data/x3/final-5k (regenerate anywhere: cd bots && uv run --group ml python -m viz.figures_x3 dataset); config spec in engine/src/batch.hpp; load with sim.load.load_shards
20:02 — NOTE X3 batch check (spicesim batch, 5,000 final-like games, seeds 700001+, 500 ticks, 20 teams, 39-42 stores, 15 rotating seats + 5 zoo): median vs baseline A 1.067 / A+ 1.198, p10 0.709 / 0.788; 0 zero-store games for ours (zoo_go 3,783). data/x3/aplus-5k
20:05 — START X13 referee A+ vs A (final-500 + default-50, 20 seats, port 8081)
20:05 — START X14 loop 2 on the batch runner (Las Vegas maps + Monte Carlo settings)
20:05 — START I4 AWS scripts ready; waiting for deploy/aws/server.env
20:05 — DONE X11 277c826
20:05 — DONE X12 ae10192
20:08 — DONE X6 277c826 (candidates reach the referee as cpp@ specs from champion.runtime; batch runner takes any registered policy + params, labelled seats; combos A/C/A+ went through it)
20:08 — START X5 fork running: replay a real-server match in the engine from flight records, per-tick diff
20:08 — PROGRESS X9 60 ALGO_DECISIONS §5: X3 throughput + generator/MC rows; parity row waits for X5
20:11 — DONE B10 bots/learn/gates.py (+tests/test_gates.py): paired per-game ratio, bootstrap 95% CI of the median, sign test, p10 vs base, zero-store check; gate = CI low > 1 AND median >= +1.5% AND p10 drop <= 0.01 AND no more zero-store
20:11 — NOTE B10 on data/x3/aplus-5k (5,000 paired games): A+ vs A median x1.136, 95% CI [1.127, 1.145], wins 71.7% of games, sign p ~1e-207, p10 vs baseline 0.864 vs 0.785, 0 zero-store -> ACCEPT (sim). A vs baseline x1.057 [1.049, 1.069]
20:11 — DONE B3 98bc181 (Ioan: arena/maps.py, final20-s1..s4.zip in the organizers' upload format, used by every referee game)
20:11 — DONE B8 docs/research/SOURCES.md + IDEAS_DOSSIER.md + FINDINGS_RESEARCH.md (competition situations -> predictions -> tests)
20:11 — DONE B5 68f4854 benchmark only (X3: 2.9 -> 33.8 final-like games/s, 1 -> 20 threads); hot-loop profiling skipped: 100k final-like games ~1 h is not a bottleneck
20:11 — NOTE B2 = X5 (fork running)
20:11 — NOTE audit: no hardcoded team/store/supplier/zone names in the live paths (C++ bot, policies, Python bot): roster from lobby/leaderboard, entities by server id, maxStoresPerTeam from auction settings (fallback 2); generator re-check after R3: 0 rejected in 12,000 maps (2-40 players); FINDINGS_RESEARCH corrected vs hypotheses.jsonl (discount gain per seed block +23 / +8.4 / +13.3 %, premium pricing -11 / -33 % vs A; unsupported '30-45 ms sniper' claim removed)
20:11 — PROGRESS X5 real-server parity: bots/sim/replay_parity.py replays a recorded arena match (all seats' flight records) in the engine with script policies and diffs every tick
20:11 — NOTE X5 2 real games on the local Java server (A: 2 py:baseline + 2 cpp:baseline, 40 ticks; B: cpp:auction_a1 + cpp:baseline + 2 py:baseline, 60 ticks): auction 48/48 rounds identical, team-ticks (cash+score+revenue) 392/392 exact, store-ticks (rating+stock) 784/784 exact, final scores equal to the credit, max |score diff| 0; 1,307 live actions replayed (prices 199, orders 584, cancels 524)
20:11 — NOTE X5 needed 2 replay hooks (no engine rule bug found): forced SEQUENTIAL auction order (GameSettings.auction_order) and equal-price queue order = real contract id (Order.tie_key / script "key"); engine trace adds team_ticks (leaderboard after every tick). Default sims unchanged (empty order = shuffle, key 0 = submit order)
20:11 — NOTE X5 finding: shuffling only the equal-price queue ties (+ auction order) moves final scores by up to 24 % (game A: 6/156 team-ticks exact, max gap 62,892) — everyone orders the cheapest supplier at list price, so queue position decides who gets stock (supports max_supplier_premium / submitting orders early in the tick)
20:11 — NOTE X5 live timing: 3 of 584 orders (C++ seat, game B) were stamped by the server one tick after the tick the bot had seen (endTick - duration); replay uses the server stamp
20:11 — FIG X5 docs/results/X5/parity.png Real server vs our engine replay: 392/392 team-ticks identical in 2 games; shuffled queue ties break it (6/156)
20:14 — DONE X5 7fd4715 (replay_parity + engine replay hooks; ctest 14/14, pytest 88 green after rebase on X3/B10)
20:16 — NOTE X5 verified by X (re-ran sim.replay_parity on both recorded games with a fresh spicesim_c build): 156/156 + 236/236 team-ticks exact, 312/312 + 472/472 store-ticks, auctions 24/24 + 24/24
20:16 — DONE B2 7fd4715 (= X5)
20:16 — DONE X9 ALGO_DECISIONS §5: throughput (X3), generator/MC, parity (X5); µs/decision rows by MATEI
21:40 — NOTE LOOP2 round 2 (spicesim batch, B10 gate = paired per-game ratio + bootstrap 95% CI + sign test; Las Vegas generated maps 13-14p = 39-42 stores + Monte Carlo hidden settings; 20 teams = 15 rotating seats + 5 zoo, 2/team, SEQUENTIAL): 28 tweaks of A+ tuned on S0 (1,000 games each): only d5_thr250 passes (x1.019 CI [1.001,1.035]); S1 (3,000): hold x1.023 [1.012,1.038], d5 x1.022 [1.011,1.036], d5_thr250 x1.020 [1.008,1.029] pass, hc0.30 / res50k fail
21:40 — NOTE LOOP2 guards S1 vs A+ (3,000 games each): hold passes everywhere (MC length x1.019, 150 x1.030, 50 x1.016, Default map x1.036); discount alone only helps at 500 ticks
21:40 — NOTE LOOP2 ACCEPT A+2 = A+ + hold_price_until_stock + price_discount_long 5 + long_game_ticks 250 (docs/results/LOOP2/a_plus2.json). S2 (5,000 games): 500 ticks x1.047 [1.039,1.058] vs A+, x1.018 [1.009,1.027] vs hold-only; MC length x1.025 [1.019,1.030]; guards vs hold-only 150 0.992, 50 0.999, Default 1.004 (all within 2%); 0 zero-store games. NB: champion comboA already has hold=true (LOOP1 a_plus.json dropped it) -> vs the live champion the new part is discount 5 from T>=250 + premium cap 6
21:40 — NOTE LOOP3 round 3 (base A+2, 1,000 games S0 at 500 ticks + MC length, then S1 3,000): new param discount_off_last (default off, doctest) 5/15/40, thresholds 200/300, discount 6, 1-credit discount at all lengths, premium cap 4/8 -> none passes; best off15 x1.009 [0.998,1.018] at 500, x1.005 [0.999,1.010] MC -> rejected; A+2 stands. Probe +-10 is already modelled in the sim (cap -> T bounds, plan_T at the 80% point)
21:40 — NOTE LOOP3 robustness S2 (2,000 games each, 500 ticks): A+2 best in every field; A+ vs A+2 = 0.980 (10 zoo seats), 0.956 (16 teams), 0.971 (24 teams); A (M7 params) 0.83-0.85; 0 zero-store
21:40 — FIG LOOP2 docs/results/LOOP2/loop2.png Round 2: 28 tweaks of A+ vs A+ in the same games (95% CI); kept = hold + discount 5 from 250 ticks
21:55 — NOTE LOOP2 re-check after X5 engine change (supplier-queue tie order), fresh block seed0 4000001, 2,000 games: A+ / A+2 = 0.961 [0.951,0.972] at 500 ticks, 0.984 [0.976,0.991] MC length; A+ with hold / A+2 = 0.978 [0.970,0.989] / 0.989 [0.983,0.995] -> A+2 still best. Candidate for the real-server referee: A+2 vs champion (comboA, already has hold)
21:01 — NOTE REFEREE A+ vs A (real server, 20 seats, final20 maps, 4 games/scenario): final-500 median 1,989,940 vs 1,339,194 (x1.486), default-50 x1.079, 0 zero-store -> REJECTED only because C++ seats crashed (8/9 and 4/4 non-finished seats); verdict void, rerun after the fix
21:01 — DONE C++ crash root cause (Ioan's "tick-1 death"): cpp-httplib read-only thread_local regex/set objects; MinGW static TLS destroys them after their storage is freed when a thread exits -> heap corruption 0xC0000374 / 0xC0000005. Trigger: sniper thread stopped at PLAYING start (stage playing:stop_sniper). gdb (RelWithDebInfo + _GLIBCXX_ASSERTIONS, all 20 seats): run_dtor_list -> ~unordered_set<case_ignore> on 0xfeeefeee. Fix: engine/third_party/httplib.h thread_local -> static (read-only), documented at the top
21:01 — NOTE crash A/B (20 x cpp:auction_a1, final20 maps, 20-30 ticks): old binary 6/20 + 12/20 bots dead; state-parsing guard only 2/20 + 4/20; httplib fix 0/20 in 4 games (final20-s1/s2/s3 + one under gdb: 0 signals) = 80/80 FINISHED
21:01 — NOTE arena.match exit forensics fix: exited_during_game now true for any self-exit with a non-zero code (tick-1 crashes in short games were inside the old 25 s window and counted as clean); SPICE_CPPBOT_BIN env selects another bot binary (debug builds)
21:01 — NOTE B10-verified on fresh seeds (9,000,001+, 4,000 paired games each, gates): vs champion A at 500 ticks A+ x1.146 [1.134,1.158], A+2 x1.169 [1.159,1.182]; Monte Carlo game length A+ x1.029, A+2 x1.028; A+2 vs A+ x1.019 [1.008,1.029] at 500, x0.996 (tie) MC
21:02 — NOTE zoo_ref -> 7afbe49 (httplib crash fix; zoo policy code identical to a212a7d): referee zoo bots no longer die at tick 1
21:03 — START X13 rerun referee A+2 vs A with the fixed bot (final-500 + default-50, 20 seats, port 8081)
21:18 — NOTE LOOP4 robustness (spicesim batch, 2,000 paired games/field, Las Vegas 13-14p maps + Monte Carlo settings, 20 teams, 2/team, SEQ; learn.gates): A+2 vs champion A = cap 500t x1.164 [1.149,1.185] / MC x1.023; sniper 500t x1.142 [1.127,1.157] / MC x1.025; mixed 500t x1.150 [1.138,1.163] / MC x1.029 -> the edge survives last-second sniping. A+2 vs A+ significant only in cap 500t (x1.017); tie under sniper/mixed
21:18 — NOTE LOOP4 rival strength (500t): A+2 vs A with 10 zoo seats x1.161, 15 zoo seats x1.077 [1.050,1.108], 12 copies of combo A as rivals x1.123 (cap) / x1.115 (sniper); 0 zero-store everywhere
21:18 — NOTE LOOP4 new ideas on A+2 (S0 1,000 games, mixed regime, 500t): price_discount_long_frac 0.10/0.125/0.15 = 0.978/0.995/0.979, explore_ticks 12 = 0.980, reserve_cash 20k = 0.984 -> all rejected; A+2 stands. New param price_discount_long_frac (default 0 = off) + doctest
21:18 — FIG LOOP4 docs/results/LOOP4/loop4.png A+2 vs champion across auction styles and rival fields; new ideas rejected
00:11 — NOTE REFEREE rerun A+2 vs A, FIXED bot (real server, 20 seats, final20 maps): 0 errors / 0 crashes in 160 seat-games (crash fix holds live); final-500 x1.186 (2.05M vs 1.73M median), default-50 x0.930 -> REJECT (scenario rule). Bootstrap 95% CI of the per-scenario ratio (20 seats each): final-500 [0.97, 1.54], default-50 [0.83, 1.07] -> neither is significant at 4 games/scenario; the referee is underpowered (AWS: many more games)
00:11 — START referee A+discount-only (champion + price_discount_long 5 from 250 ticks; identical to the champion below 250 ticks by construction) vs A
00:11 — DONE HTTPS for the C++ bot: scripts/tls_tunnel.py (stdlib asyncio, plain 127.0.0.1 -> TLS with SNI + system CAs, happy eyeballs: Windows localhost IPv6 stall was 2 s/connect) + spicebot_cpp --host-header; run-champion.sh starts it for https:// servers; bad API key -> exit 2 (supervisor stops). End-to-end through a self-signed TLS server: 4-bot match, all FINISHED, 24/36 snipes accepted, 0 errors, snipe RTT median 4 ms
00:18 — NOTE speed (measured): gdb-sampled profile of final-like games: ~70% of sim time in DemandEstimator::estimate (loss_pools 38% self, java_round 15%), engine ~8%; build flags give nothing: -O3 24.3-24.9, LTO+march=native 23.3-24.6, PGO+LTO+native 23.7-24.0 games/s (200 games, 8 threads) -> algorithmic lever (warm-started estimator) next
00:18 — NOTE review + AWS plan + speed research: docs/research/REVIEW_AND_AWS_PLAN.md (correctness, overfitting/winner's curse, sim-real calibration, completeness, AWS step-by-step from the neuromorphic-gestures account, 13 AWS jobs, speed plan)
00:35 — NOTE REFEREE A+discount-only vs A: final-500 x1.371 (3.10M vs 2.26M median, 0 errors), default-50 x0.940 -> REJECT by the 3% scenario rule. But at 50 ticks every bot probed cap=5 (T in [50,59] < 250), so the candidate ran the champion's exact code path: default-50 is an A/A test and its 6% gap is pure seat/seed noise. Recommendation: switch champion (needs team OK to override the rule)
09:28 — DONE X13 referee: A+2 rejected (rule), A-disc rejected (rule); both 50-tick vetoes are noise (A-disc default-50 = A/A); champion unchanged until X19
09:28 — DONE X14 loops 2-4 (docs/results/LOOP2, LOOP4; bots/learn/loop2.py, loop4.py)
09:28 — BLOCKED I4 deploy/aws/server.env ready, hotspot OK (outbound 22 works) but the AWS security group does not allow SSH from the hotspot IP -> user adds it
09:28 — START X15 findings: docs/research/FINDINGS_RESEARCH.md + REVIEW_AND_AWS_PLAN.md (audit corrections applied)
09:28 — DONE X18 merged organizers' zones[].storeIds; both bots use it (tests C++ + py); champion's auction now uses full topology live
09:28 — START X17 simulator speed (fork): identical-result optimizations first, warm-start behind a param
09:28 — START X19 paired large A-disc vs A test (needs AWS + rebuilt server)
09:28 — START X7 map remake (fork): gains + what changed, more visual
09:28 — START X8 deck + design record (fork), FlowStage recipe without the cinematic parts
09:28 — NOTE audit (fork, read-only): fixed claims in REVIEW_AND_AWS_PLAN.md — A-disc referee is x1.371 by median but x1.086 by mean, 8 seats/side, CI [0.73,1.81] -> not significant; winner's-curse example A+2 was wrong (like-for-like 1.018 loop vs 1.019 fresh); referee rule (unpaired medians + 3% veto) gives false rejections; pytest now 90
09:34 — DONE X8 deck/SpiceRush.pptx (14 slides, 122 numbers read from repo files at build time, calm fades), docs/DESIGN_RECORD.md/.html, SHOWROOM.html; review fixed the winner's-curse slide, A+ settings row, A-disc 'not significant' wording
09:36 — DONE B7 b320add deck skeleton = X8 (deck/build_deck.js, 14 slides, 122 sourced numbers)
09:36 — NOTE commit f319777 says "X7:" but it is the deck (X8); X7 = map remake (fork running)
09:36 — NOTE organizers' final target "tested on Linux + Windows": Linux test not done yet -> MATEI_TASKS_2 item 1 (Arch box)
09:40 — DONE X7 bce5f81 map remake merged: /map = journey of every version (what changed + gains with CIs, same-code detection), every idea tried, watch a game (paired replays); reviewed (routes 200, headless render, numbers match reports)
09:40 — DONE B6 bce5f81 shared viz = X7
09:40 — NOTE /api/compare paired test (default map, 8 teams, opponents.json rivals, 500 ticks, 20 games): A-disc vs A x0.968 [0.926, 0.988] -> discount gain is field-dependent; X19 must include this field before any switch
09:40 — NOTE team/X_TASKS_2.md (new) + team/MATEI_TASKS_2.md (updated: Linux check, referee rule fix, field-dependence of the discount)
09:53 — DONE X17 fec9388 simulator ~2x faster (45.9 vs 18.7-24.3 games/s, 8 threads), outputs byte-identical vs the old code on fresh builds of both (x19-paired-500, x19-paired-mc, len-260: 3,003 rows each); est_warm (another ~2x, score-neutral x1.0017 [0.993,1.008]) behind a param, default off; ctest 14/14, pytest 90
09:53 — DONE X7 737540d /map simplified: the game map first (auto-loaded game, play/slider), one-line journey strip, all details in closed Bonus sections
09:53 — NOTE AWS reachable (security group updated): 2 vCPU Graviton2, 1.8 GB RAM, disk 92% full -> batches with a 1 GB disk guard, one compile job, nice 19; measured 4.7 games/s on 2 threads (old code) vs this PC ~46 -> big jobs run on the PC, AWS only for small background sweeps
09:53 — START X19 local: x19-paired-500 + x19-paired-mc (100k paired games each, fresh seeds 20,000,001+ / 21,000,001+)
09:59 — FIG X11 docs/results/X11/champion.png Combo A on the real game server: every scenario's ratio with its 95% range (ACCEPT, +12.4%)
09:59 — FIG X12 docs/results/X12/loop1.gif Self-improvement round 1: 27 ideas tried one by one, the one kept (supplier premium cap 6) lights up (animated)
09:59 — FIG X13 docs/results/X13/referee.png Real game server, 4 games per test: A+2 and A+discount ranges all cross 1.00, too few games to decide
09:59 — FIG X14 docs/results/X14/loops2-4.gif Rounds 2-4: tweaks vs the current best, then A+2's edge across auction styles and game lengths (animated)
09:59 — FIG X15 docs/results/X15/findings.png What the long-game discount is worth, by kind of evidence: simulator vs real server vs default 8-team map
09:59 — FIG X16 docs/results/X16/crash.gif 20 bots per game: 6 and 12 died at the start, 2 and 4 with the parsing guard, 0 after the library fix (animated)
09:59 — FIG X17 docs/results/X17/speed.png Where simulation time goes (70% demand learning) and why compiler tricks gave no speed
09:59 — FIG X18 docs/results/X18/topology.gif Organizers' storeIds: each zone now lists its stores from the start (default map, 8 zones, 24 stores) (animated)
09:59 — FIG X19 docs/results/X19/plan.png The deciding test: 360,000 paired games on fresh seeds (500 ticks, random length, length sweep)
09:59 — FIG X2 docs/results/X2/tunnel.gif Our C++ bot reaches an https:// server through a local TLS tunnel: 24/36 snipes, 0 errors, 4 ms (animated)
09:59 — FIG I4 docs/results/I4/aws.gif How the AWS runs fill up: resumable 1,000-game shards at the lowest CPU priority with a disk guard (animated)
09:59 — FIG X7 docs/results/X7/map.png The new map page: one game replayed on the organizers' map, our outposts ringed
09:59 — FIG X8 docs/results/X8/deck.gif The 14-slide deck, every number read from the repo at build time (animated)
14:06 — DONE X19 local run (PC, 14 threads; 100k paired games each): A_disc vs A x1.147 [1.145, 1.149] at 500 ticks, x1.144 [1.142, 1.146] random length 450-550; A_plus2 vs A x1.151 [1.149, 1.153] / x1.149 [1.147, 1.151]; p10 0.85 vs 0.75, zero-store 0. Superseded: the champion now carries MATEI's guarded discount (Ioan, 60c303c), so no switch from this test.
14:06 — DONE I4 AWS works (existing instance, nice 19, disk guard); slow (2 CPUs) -> only small background jobs (len-240, len-260)
14:06 — NOTE X7 map = IOAN_REGELE's Simulation Dashboard (game server /simulator/index.html); dashboard /map redirects there (SIMULATOR_URL), our old map page removed (user request)
14:06 — START X20 between-rounds kit
14:11 — SIGNAL HUMANS game length on Sunday: champion (bidding-v1) was validated with playingTicks known (500) but run-champion.sh passes no --playing-ticks and champion.json has no prior_playing_ticks -> auction values on the 50-tick prior. Decide: --playing-ticks 500 at launch, or prior_playing_ticks 500 in champion.json (probe still corrects)
14:11 — START X22 deck refocused on findings + human insights, strategy slide for the new champion
14:15 — DONE X22 deck = six lessons (we believed / data said / we changed), credited per finder, strategy slide = new champion (x1.118 sniper / x1.129 mixed vs previous champion, playing-research); 12 slides, notes 0:00-10:00, 77 sourced numbers. Open: MATEI to confirm A2 cost (ALGO_DECISIONS 20,000x vs ALGOS_REPORT ~100x)
14:19 — DONE X20 between-rounds kit (bots/learn/between_rounds.py): round summary from our flight record + 8 variants around the new champion x 300 paired games in ~80 s at 500 ticks + KEEP/SWITCH recommendation (never auto); test run: KEEP (select 1.0 x0.872, min_owned 2 x0.857, discount off x0.925, carry-over/jump ±/select 2.0 = 1.000); recorder adds 'world' + 'explain' notes (record only); run-champion.sh CHAMPION_FILE (default unchanged). COMPETITION_DAY.md 'Between rounds' section
14:24 — SIGNAL IOAN_REGELE champion playing_ticks 500 (c96e392) is EXACT: HorizonBelief.plan_T returns it and ignores the contract-cap probe, so an unannounced 450- or 550-tick round plans the endgame for 500 (stock bought for ticks that never come / wind-down 50 ticks early). Proposal (humans approve): champion.json prior_playing_ticks 500 instead of playing_ticks 500 -> auction-time valuation identical (plan_T = 500 before the probe), T = 500 games identical (cap 50 -> 500..509 -> plan_T 500), other lengths follow the cap; an ANNOUNCED length still becomes exact via --playing-ticks (your main.cpp override). Caveat: the cap->T bounds assume the default 10 % contract fraction (admin-only setting; bots cannot read it).
14:28 — START X23 rival-aware strategy: rivals' balances/slots/owners -> budget-aware + aggressive bidding/pricing per rival; sim (sniper/mixed, zoo/self/mix/strong) + real-server paired referee
15:37 — NOTE live simulator game (20 seats, final20-s1, 500 ticks, 4 seats each): length_robust 3.14M avg (8 outposts, customer-share 431), zoo_aggressive 2.20M, champion 1.98M (8, 272), rival_aware 1.32M (4 outposts: the small final shot loses in the ascending re-bid auction), bid_live3 0.55M (3/4 seats won 0 outposts). Auction median price 3,565 vs 4-7M revenue -> the money is after the bidding. Earlier run 145449: plain C++ baseline 7.1M/4.2M vs champion 3.0M/2.0M. Champion logs: 20 'Insufficient balance' contract failures in 4 seats
15:37 — SIGNAL MATEI bid_live3 won 0 outposts in 3 of 4 seats live (simulator 20261205-153023)
15:37 — START X25 post-bidding strategy research (profit after the auction + rival-aware pricing/supply; user's main focus)
20:02 — DONE X25 after-bidding research: rating race pricing (rr_lambda 1) + stock buffer 0.02 -> x1.047-1.080 vs length_robust in every field (2,000 paired sims/field, identical auction, A/A 1.0000). Real-server referee running. Summary of all X findings: docs/results/X_FINDINGS.md. Code on branch X (commit 4973474).
20:02 — DONE simulator UI on branch X (8159046): 'Doing now' per team (leading / outbid / waiting / full; playing: last contract or price), 'Won at auction (price)', 'Contracts', waiting list per open round. UI tests 15/15. Ioan: review for main?
20:02 — SIGNAL HUMANS: champion switch candidates length_robust (live ACCEPT +51 %) and after_bid (sims +5-8 % on top, live pending).
00:02 — DONE X25 live: after_bid vs length_robust, 8 paired real-server games, 500 ticks: INCONCLUSIVE x1.332 [0.813, 1.650] (mean +33 %, CI includes 1), 0 errors, 0 zero-store. NOTE: Ioan's VB-07/VB-08 already include X25; VB-08 has not played on the real server. NOTE: Ioan's L3 screen answers X26 (one premium store only x0.69: rejected).
00:13 — REVIEW VB-08/VB-09 (Ioan): VB-09 value_bidder_afford = VB-08 + reserve_cash 20k + a1_wc_ticks 1 -> sims x1.10 vs VB-07 (600 games, 80 % better), x2.80 at 40k start cash (0 zero-store seats vs 195), self-play x1.03 (p10 0.876). Matches the trial logs (winners pay 80-92k; VB+ capped at 44k) and the user's 'bid highest on the best store' insight. Chain vs champion in sims: VB x1.38, VB+ ... VB-07 x1.11 vs VB+, VB-09 x1.10 vs VB-07; NO direct VB-09 vs champion number and NO real-server game yet. SIGNAL HUMANS: VB-09 = best champion candidate; switch after a real-server paired referee VB-09 vs champion (>= 8 games, 500 ticks).
00:43 — DONE VB-09 vs champion, 20,000 paired sims (docs/results/vb09-vs-champion): in-sample x1.85-2.5 (opponents = GA pool, optimistic); HELD-OUT x1.19-1.25 (unseen fields, sniper auction, fresh seeds). DANGER: when rivals also bid big, VB-09 ends with 0 stores (DNQ) in 25 % of seats (16 VB-09 rivals) / 11 % (high payers); champion 0. Recommendation: fix the never-DNQ guard (VB-10) before switching.
08:38 — DONE VB-11 held-out (10,000 sims): x1.16-1.24 vs champion in every unseen field incl. arms races (16 VB-09 rivals x1.163, high payers x1.195); zero-store 40 / 19 of 6000 seats (VB-09: 1485 / 681; champion 0). SIGNAL HUMANS: VB-11 can replace the champion (team call). PROPOSAL VB-12 (docs/proposals/vb12/IOAN_VB12_PROPOSAL_X.md): probe bids measure the bid-path latency, final shot aimed at a log-normal tail quantile (lead ~150-250 ms instead of 0.4-1.3 s), must-win rounds with a safe z; models: P(keep|highest) 0.70-0.85 -> 0.95-0.98 at 40-80 ms latency.
- 2026-12-06 VB-12 (X) -> **docs/proposals/vb12/IOAN_VB12_PROPOSAL_X.md** (for Ioan). Implemented, all params default off, champion
  unchanged; candidate `value_bidder_vb12` = VB-11 + measured late final shot + insurance bid + probes on their own thread.
  Random-network real-server sweep (audited against the true arrival times): every timing rule misses 1-3 % of final shots,
  VB-11's included -> insurance (full-amount bid ~1 s before, final shot only if outbid). Insured sweep next.
