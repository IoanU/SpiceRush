# IOAN_REGELE status

14:06 — SIGNAL LIVE_BOT_READY — C006, Windows, smoke match on the local Java server (port 18084). cpp:fixed and py:baseline finished 10 ticks with scores of 99,998 each. Both owned two stores. The C++ flight record includes the finished event. Run: runs/20261204-140605-ioan-smoke.
14:06 — C006 competitive evaluation started with cpp:fixed against the configured champion (Python baseline with hold_price_until_stock). Build and tests passed (8 CTest, 66 pytest).
14:23 — C006 REJECT cpp:fixed, mean median gain -70.49%, 0 errors flagged, all 48 C++ seats finished. Runtime source 7af9026, integration c95b88f. Python champion retained. Report: workflow/reports/C006-20261204-142321.md.
14:23 — FIG C006 docs/results/C006/median-scores.png Median final scores on the real server, 4 rotated games per scenario.
17:12 — NOTE A/A baseline of the evaluator: py champion vs itself in the opponent league, 4 games/scenario -> scenario ratios 1.056 / 0.890 / 1.116 (noise ~ +-11%); reports/league-py-champion-*. Gains below ~10% per scenario need >= 8 games or a statistical rule.
17:12 — DONE I1 cpp:baseline @c74f617 REJECT -2.08% (8 games/scenario); 2/48 C++ seats froze silently at tick 1 in hidden-70 (log stops after LOBBY, flight record ends at the tick-1 event, no exception) -> same symptom as league-baseline (2/24). Not reproduced in 12 extra seats. Report: workflow/reports/I1-cpp-baseline-20261204-171236-c47833bc.md
17:12 — DONE I1 cpp:auction_a1 + M7 m7a params @c74f617 ACCEPT +14.40% (default +12.2%, hidden +23.2%, parallel +7.7%), 0 errors, 0 zero-store, 48/48 finished. Report: workflow/reports/I1-cpp-a1-m7a-20261204-171241-4b438d0c.md. SIGNAL candidate for champion (X decides; champion.json is Python-only today).
17:12 — DONE I2 branch ioan/opponent-league (opponent league by Codex + reports + I5)
17:12 — DONE I5 team/COMPETITION_DAY.md + bots/arena/preflight.py (code/key/latency/clock offset/start command), tested ALL GREEN locally
17:12 — NOTE build: engine/build has CMAKE_BUILD_TYPE empty (unoptimized) -> consider -DCMAKE_BUILD_TYPE=Release for live/eval binaries
