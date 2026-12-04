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
