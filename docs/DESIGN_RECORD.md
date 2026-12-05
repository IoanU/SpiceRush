# SpiceRush — design record

*Generated 2026-12-05 by `deck/build_record.js` from `deck/facts.json` (every number read from the repo by `deck/build_deck.js`; see `deck/numbers.json` for the source file of each one).*

## 1. What we are building
A bot for the HackITall 2026 *Spice Rush* game: each tick (≈ 2 s) a team buys spice from suppliers, sets prices and sells in the outposts it won at auction. The final: ≈ 500 ticks per match (organizers: "around, don't rely on it"), exactly 40 outposts with at most 2 per team, 3 rounds on 3 different maps, rivals' prices hidden. Our test field mirrors it: 20 teams, sequential auctions.

**Goal:** the highest score across the final rounds, with a bot that cannot crash and makes no decision we cannot explain.

## 2. Architecture
| Part | What it is | Why |
|---|---|---|
| C++ engine (`engine/`) | line-by-line copy of the organizers' Java server rules | practise millions of games offline |
| Batch runner (`spicesim batch`) | all cores, common random numbers, resumable shards | fair comparisons at volume |
| Generators | Las Vegas maps (13–14 players → 39–42 outposts); Monte Carlo hidden settings | no map memorising; robustness to what we cannot see |
| Strategy `auction_a1` | auction valuation + supply/pricing with online demand learning | 21 tuned settings, all explainable |
| Live bot (`spicebot_cpp`) | REST + SSE + last-second auction sniper, supervisor, HTTPS tunnel | same policy code as the simulator |
| Loops + gate (`bots/learn/`) | one change at a time, paired statistics, fresh seeds | keep only real gains |
| Referee (`bots/arena/evaluate.py`) | candidates vs champion on the real Java server | final say before a switch |

## 3. Key decisions and evidence
### 3.1 The engine is an exact copy
Two real games recorded on the Java server, every action replayed in the engine: 392/392 team-ticks and 784/784 store-ticks identical, 48/48 auction rounds with the same winner, 1307 live actions, largest score gap 0. Limit: this proves the code we have, on the default map; hidden constant changes on the organizers' build would not show.

### 3.2 Practise on unseen worlds
Throughput: 33.8 final-like games/s on the laptop (×11.8 vs one thread), 0.8 h per 100,000 games. Game length is now drawn from N(500, 25) in [450, 550]; loops 2–4 used a wider 30–600 prior.

### 3.3 Keep only what survives a strict gate
A change counts only if the 95% confidence interval of its per-game score ratio stays above 1, the gain is at least 1.5%, the worst 10% of games do not get worse and no extra zero-store games appear.

| Loop | Experiments logged | Games simulated | Kept |
|---|---|---|---|
| 1 | 29 | ≥ 8,300 | 1 |
| 2 | 59 | 133,000 | 2 |
| 3 | 32 | 50,000 | 0 |
| 4 | 45 | 85,000 | 0 |

Two early tuning "wins" (+5.8%, +3.4%) vanished on fresh games — that is the winner's curse, and why every keeper is re-checked on an independent block. Kept changes held up: A+2 vs A+ on an independent block (9,000,001+, 4,000 paired games) ×1.019 [1.008, 1.029], the same as the loop's like-for-like number (the loop's headline ×1.047 compared against an older A+ without hold_price_until_stock).

### 3.4 Champion and candidates
| Bot | Settings changed vs champion | Sim vs champion, 500 ticks | Random length |
|---|---|---|---|
| A (champion) | auction_a1, 21 settings (real-server referee +12.36% vs the previous champion) | — | — |
| A+ | price_discount_long 4, max_supplier_premium 6 | ×1.146 [1.134, 1.158] | ×1.029 |
| A+2 | disc_fill_guard off (not set), disc_max_rating off (not set), disc_min_rivals off (not set), est_censored_lb off (not set), select_min_owned off (not set), select_top_mult off (not set), snipe_jump_max off (not set), snipe_jump_min off (not set), max_supplier_premium 6 | ×1.169 [1.159, 1.182] | ×1.028 |
| A + discount only | long_game_ticks 250, price_discount_long 5 | not measured separately | — |

The discount only switches on when the bot expects ≥ 250 ticks.

### 3.5 Real-server referee: promising, not yet conclusive
| Run | Scenario | Candidate median | Champion median | Ratio | 95% CI (bootstrap over seats) |
|---|---|---|---|---|---|
| A+2 | final-500 | 2,054,758 | 1,731,868 | ×1.186 | [0.97, 1.52] |
| A+2 | default-50 | 244,179 | 262,517 | ×0.930 | [0.83, 1.06] |
| A + discount | final-500 | 3,097,615 | 2,260,141 | ×1.371 | [0.73, 1.81] |
| A + discount | default-50 | 274,246 | 291,596 | ×0.940 | [0.77, 1.20] |

4 games per scenario, 0 bot errors. The fixed rule rejects any scenario below −3%, so both runs were rejected — yet every interval includes 1.0.
**A/A finding:** in the 50-tick games every bot probed a contract cap of 5 (game length 50–59), below the 250-tick discount threshold, so "A + discount" ran the champion's exact code: its ×0.940 there is pure luck. **Decision:** keep the champion until a much larger, paired real-server test (AWS job 1) agrees.

### 3.6 Robustness to the simulator's blind spots (A+2 vs champion)
| Auction regime | Length | Median ratio | 95% CI | Games |
|---|---|---|---|---|
| cap | 500 ticks | ×1.164 | [1.149, 1.185] | 2,000 |
| cap | random | ×1.023 | [1.016, 1.030] | 2,000 |
| sniper | 500 ticks | ×1.142 | [1.127, 1.157] | 2,000 |
| sniper | random | ×1.025 | [1.016, 1.035] | 2,000 |
| mixed | 500 ticks | ×1.150 | [1.138, 1.163] | 2,000 |
| mixed | random | ×1.029 | [1.019, 1.039] | 2,000 |

### 3.7 Reliability
* Tick-1 crash: 6/20 and 12/20 bots died per game (a library's thread-local cleanup corrupted the heap when the sniper thread stopped); a parsing guard alone left 2 and 4; the library fix left 0 (80/80 finished). Real-server referee: 160 seat-games, 0 errors.
* HTTPS: the C++ bot has no TLS, so `scripts/tls_tunnel.py` carries it to https:// servers (started by `scripts/run-champion.sh`). Test: 4-bot match, 24/36 snipes accepted, 0 errors, 4 ms snipe round trip.

### 3.8 Speed
~70% of simulation time is the per-tick demand re-fit, ~8% the game engine. Compiler builds change nothing (games/s: -O3 24.3–24.9, LTO+native 23.3–24.6, PGO+LTO+native 23.7–24.0). Next: warm-start the fit (est. 3–10× faster, must pass the gate). The live bot needs 1.5 µs per bid and 4.9 µs per tick (p99 59 µs) against a 2,000 ms tick.

## 4. Plan (AWS)
| # | Job | Why |
|---|---|---|
| 1 | Real-server referee at scale | the local referee is underpowered (CI ±25 %) |
| 2 | 1M final-like sim games | tight CIs (±0.3 %) on the final decision |
| 3 | Big self-improvement loop (LOOP5) | 10× the evidence of LOOP2–4 |
| 4 | Bayesian/CMA-ES search over the continuous params | joint optimum instead of one-at-a-time |
| 5 | Sensitivity map | tells us where A-disc could lose on Sunday and which guard to add |
| 6 | Strong-field stress | the real field might be stronger than our zoo |
| 7 | Auction-regime sweep | the biggest sim blind spot |
| 8 | Game-length robustness | the discount switches at 250 ticks |
| 9 | Retrain MATEI's models (M10) on 1M final-like games | the old models were trained on ≤ 200-tick, 8-team games |
| 10 | Map generalization | the final uses 3 unseen maps |
| 11 | Speed work at scale | see §3.8 Speed |
| 12 | Nightly regression job | catches a bad merge before Sunday |
| 13 | Latency rehearsal | sniper margin tuning with realistic RTT/jitter |

## 5. Risks we accept
* The simulator's auction is a model of real bidding; LOOP4 tested cap, sniper and mixed regimes, but real teams may behave differently.
* Rivals in our tests are our own zoo; the real field may be stronger.
* Small real-server samples: decisions wait for the large AWS referee.

## 6. Rebuild
`cd deck && npm install && node build_deck.js && node build_record.js` · previews: `powershell -File deck/render_preview.ps1`, then `node build_deck.js` again to embed them in `deck/preview.html`.
