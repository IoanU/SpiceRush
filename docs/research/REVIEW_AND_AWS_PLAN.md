# Full review, AWS plan and speed research (X, 2026-12-05)

Plain-language summary first in every section; numbers and commands after. Everything here was measured
on this machine unless a source is linked.

## 1. Review — is it correct, is it overfit, is the app complete?

### 1.1 Correctness (what we proved)
| Check | Result |
|---|---|
| Engine = real Java server (X5) | 2 recorded live games: 48/48 auction rounds, 392/392 team-ticks, 784/784 store-ticks identical, max score diff 0 (re-run by X on a fresh build) |
| Default map / settings = organizers' | identical (audit 2026-12-04) |
| C++ champion bot stability | **was broken**: 6–12 of 20 bots died at tick 1 on 20-team maps (cpp-httplib `thread_local` + MinGW TLS → heap corruption when the sniper thread stops). **Fixed** (`7afbe49`): 0/80 deaths in 4 games; live referee 0 errors in 160 seat-games |
| HTTPS competition server | **was a blocker**: the C++ bot has no OpenSSL and refused `https://`. **Fixed** (`e2653d3`): local TLS tunnel + `--host-header`, auto-started by `run-champion.sh`; end-to-end test through a TLS server: all bots finished, 24/36 snipes accepted, 0 errors, 4 ms snipe RTT |
| Hard-coded names | none in live code: roster, store/supplier/zone ids, stores-per-team all read from the server |
| Game-length probe live | 500-tick referee game: probe hits "limit of 50 ticks" → T ∈ [500, 509] → long-game discount active (as designed) |
| Crash bookkeeping | arena.match counted tick-1 crashes in short games as clean exits → fixed (non-zero exit = crashed) |
| Tests | ctest 14/14, pytest 90/90 (incl. new storeIds tests), CI green |

### 1.2 ML / overfitting (is the improvement real?)
Plain language: we tested ~70 ideas; the risk is that we kept the luckiest one. We guarded against that three
ways — fresh seeds, a statistical gate, and the real server — and the gains shrink a little but survive.

* **Runtime has no learned black box.** The champion uses no trained model at runtime; it uses the exact game
  formula plus two online estimators (demand-per-customer and elasticity, fitted to our own sales each tick).
  MATEI's LightGBM / NN models were evaluated and *not* shipped (A3 tied A1; NNs 60× worse than the formula).
  → No train/test overfitting risk in the live bot.
* **Selection bias (winner's curse).** *Corrected by the audit (2026-12-05):* the loop's ×1.047 for A+2 compared
  against an A+ *without* hold_price_until_stock; the like-for-like loop number (A+2 vs hold-only, block S2) is
  ×1.018 [1.009, 1.027] and my independent fresh block (seeds 9,000,001+, 4,000 paired games) gives ×1.019
  [1.008, 1.029] → no shrinkage for A+2. The real winner's-curse examples are the two tuning "wins" below that
  vanished on fresh seeds — which is why every accepted change needs an independent block.
* **Gate** (`bots/learn/gates.py`): paired per-game ratio, bootstrap 95 % CI, sign test, worst-decile and
  zero-store checks. Most tweaks (60+ of ~70) were rejected; two big tuning "wins" (+5.8 %, +3.4 %) vanished
  on fresh seeds.
* **Sim → real calibration.** At 500 ticks the sim predicts A+2/A ≈ ×1.14–1.17 (cap, sniper, mixed auctions);
  the real-server referee measured ×1.186 (median ratio). At 50 ticks the sim predicts ≈ ×1.00–1.02; the referee
  measured ×0.930. Seat-bootstrap 95 % CI per scenario = [0.97, 1.52] at 500 ticks and **[0.83, 1.07] at 50
  ticks** → the 50-tick "loss" is **not evidence of a real loss**; the local referee (4 games per scenario) is
  underpowered. Resampling whole games instead of seats gives [1.02, 1.44] at 500 ticks, so A+2's long-game gain
  is probably real.
* **The referee rule itself causes false rejections** (audit): it compares *unpaired medians* of 8–20 seats with a
  3 % per-scenario veto. Proof: in Adisc-vs-A the 50-tick scenario ran the champion's exact code path for both
  sides (every bot probed cap 5 → T ≤ 59 < 250, so the discount never switched on) and still came out ×0.940.
  Fix: paired per-game ratios and veto only if the CI upper bound is < 0.97, or many more games (AWS job 1).
* **Known sim blind spots** (stated, partly tested): the sim auction is a sealed cap model (LOOP4 re-tested under
  sniper and mixed regimes: the edge holds, ×1.14–1.15 at 500 ticks); rivals are our zoo, not real teams
  (LOOP4: even with 12 copies of combo A as rivals A+2 keeps ×1.12); real rating dynamics on the organizers'
  build may differ in constants (parity proves the code we have, not hidden constant changes).

### 1.3 Champion decision (current)
| Candidate | What changes vs champion A | Sim (fresh seeds, vs A) | Real server |
|---|---|---|---|
| A+2 | discount 5 from T ≥ 250, premium cap 6 | ×1.169 at 500, ×1.028 MC length | ×1.186 at 500, ×0.930 at 50 (both n.s.) → rejected by the 3 % scenario rule |
| A + discount only | discount 5 from T ≥ 250 (identical to A below 250 ticks *by construction*) | not simulated exactly; closest: discount 4 from 300 ticks ×1.133 (one block) — **estimate** | final-500: ×1.371 by median but ×1.086 by mean, 8 seats per side, CI [0.73, 1.81] seats / [0.93, 1.54] games → **not significant**; default-50 ×0.940 = A/A noise |
Decision (user, 2026-12-05): switch only after a less luck-based, much larger test → AWS job 1/2 with paired
games (common random numbers), many seeds, and the rebuilt organizers' server (zones[].storeIds). Note: with
storeIds the live bot knows the full topology during the auction, so `auction_a1` now takes its full-topology
branch live (as in the sim); all earlier referee runs used the fallback branch → re-test on the new server.

### 1.4 Is the app complete?
| Area | State |
|---|---|
| Engine, batch runner, generators (Las Vegas maps, Monte Carlo settings), parity | ✅ |
| C++ live bot (REST, SSE, sniper, recorder, supervisor, HTTPS tunnel, crash fix) | ✅ |
| Strategy + loops 1–4 + gate | ✅ (final champion pick pending the referee) |
| Competition-day checklist (I5) incl. https + exit codes | ✅ |
| Dashboard / live map / Ioan's simulator dashboard | ✅ |
| **Open:** deck (X7/X8/I3), handoff (X10), AWS runs, more real-server games | after this plan |

## 2. Connecting to your AWS server — step by step

Your existing instance (neuromorphic-gestures, `deploy/server.env`) runs the paper traders and is a small
2-vCPU box (t4g.small per `team/AWS_SETUP.md`). **Do not run batches on it** — it would starve the traders.
Use the same AWS account and key, and start a separate compute instance for SpiceRush.

1. **Network:** SSH is blocked on the office network → switch the laptop to the **phone hotspot** (same as
   `neuromorphic-gestures/deploy/hotspot.sh`). In the AWS console → EC2 → Security Groups → the group of
   the new instance → *Inbound rules* → allow TCP 22 from *My IP* (the hotspot IP; it changes, re-add it).
   (I tried from the office network: connection timed out, as expected.)
2. **Launch the compute instance** (EC2 → Launch instance):
   * AMI: Ubuntu 24.04 LTS, **arm64** (Graviton).
   * Type: **c8g.16xlarge** (64 vCPU) for the batch jobs; **Spot** request (≈ 60–90 % cheaper; jobs are
     resumable shards, so an interruption costs only the unfinished shard). c7g/c8g on-demand if Spot is unavailable.
   * Key pair: the existing `trading-key` (already in `server.env`), storage 50 GB gp3.
   * Security group: SSH from your IP only. Nothing else needs to be open (the Java game server listens on
     localhost on the instance).
3. **Point SpiceRush at it:** edit `deploy/aws/server.env` (already created from neuromorphic-gestures'
   copy, git-ignored) → set `HOST=ubuntu@<new instance public IP>`; keep `KEY=`.
4. From Git Bash in the SpiceRush folder, on the hotspot:
   ```bash
   bash deploy/aws/setup.sh        # once: g++, cmake, tmux (+ add: openjdk-21-jre for the referee jobs)
   bash deploy/aws/push.sh         # engine sources -> instance, Release build of spicesim
   bash deploy/aws/run.sh cfg.json final-1m   # batch in tmux (resumable)
   bash deploy/aws/pull.sh final-1m            # results -> data/aws/final-1m
   ```
5. **Stop (or terminate) the instance when a job finishes** — cost runs while it is up. Spot + stop is the
   cheapest; shards and the manifest mean a stopped job resumes with the same `run.sh` command.

## 3. Ten-plus things to run on AWS (ordered by value for Sunday)

| # | Job | Why it matters | Size / time on 64 vCPU (est. from 1.7 games/s/thread measured) |
|---|---|---|---|
| 1 | **Real-server referee at scale**: 8–16 Java game servers in parallel on one box, A-disc vs A vs A+2, 500 + 50 ticks, ≥ 40 games/scenario | the local referee is underpowered (CI ±25 %); this is the only real-server evidence. Turns "n.s." into a decision | 16 servers × 20 bots ≈ 320 processes; ~6 min/game → ~160 games/h |
| 2 | **1M final-like sim games** (Las Vegas maps 13–14 players, Monte Carlo settings, 500 ticks + MC length), A / A-disc / A+2 / baseline / zoo | tight CIs (±0.3 %) on the final decision; robustness map by hidden setting | ~100 games/s → ~3 h |
| 3 | **Big self-improvement loop (LOOP5)**: 50–100 hypotheses × 10k games each, two fresh validation blocks, gate | 10× the evidence of LOOP2–4; finds small (+1 %) robust gains we cannot see locally | ~1M games, ~3 h |
| 4 | **Bayesian/CMA-ES search over the continuous params** (haircut, reserve, discount, thresholds, premium) with the gate as the acceptance step | joint optimum instead of one-at-a-time; Optuna already in MATEI's toolkit | 200 trials × 5k games |
| 5 | **Sensitivity map**: performance vs each hidden setting (dpc, k, penalty, rating, T) from job 2 | tells us where A-disc could lose on Sunday and which guard to add | analysis of job 2 (no extra compute) |
| 6 | **Strong-field stress**: rivals = copies of our best, of MATEI's tuned variants, and of the zoo in mixtures (0–100 %) | the real field might be stronger than our zoo; check no regime flips the decision | 200k games |
| 7 | **Auction-regime sweep**: cap / sniper / mixed with varying early-bidder share and bid increments | the biggest sim blind spot; quantify how much of the edge depends on rivals' bidding | 200k games |
| 8 | **Game-length robustness**: T ∈ {50,…,600} fixed, plus probe error ±10, and "organizers lie" (T outside prior) | the discount switches at 250 ticks; confirm no cliff around the threshold | 150k games |
| 9 | **Retrain MATEI's models (M10) on 1M final-like games** and re-test A3/stacking at 500 ticks | the old models were trained on ≤ 200-tick, 8-team games; maybe they help now | LightGBM on 20M rows: minutes on 64 cores |
| 10 | **Map generalization**: 10k fresh Las Vegas maps never used for tuning, plus the 4 referee maps and the Default map | the final uses 3 unseen maps; confirm no map-specific overfit | 100k games |
| 11 | **Speed work at scale**: profile on Linux with `perf` (unavailable on Windows), PGO with a Linux profile, mimalloc | see §4; Linux tooling gives line-level profiles | minutes |
| 12 | **Nightly regression job** (systemd timer): every push to main → 20k-game check vs the champion + a 4-game real-server smoke | catches a bad merge before Sunday | ~15 min per run |
| 13 | **Latency rehearsal**: run the champion bot on AWS against a server in another region to measure snipe timing under real WAN RTT (the final server is remote) | sniper margin tuning with realistic RTT/jitter | 1 h |

## 4. Speed — what is slow, what will not help, what will

### 4.1 Measured (this machine, final-like 500-tick games)
* **Profile** (gdb stack sampling, only 40 samples of a 1-thread batch → ±8 % per frame): **~70 % of simulation time is the
  online demand estimator** (`DemandEstimator::estimate` → `loss_pools` 38 % self, `java_round` 15 %); the game
  engine itself ≈ 8 %. Each tick each team re-fits (dpc, k) by a 17×17 grid at 3 zoom levels
  (≤ 867 loss evaluations × up to 60 observations × zones).
* **Compiler flags do not help**: baseline -O3 24.3–24.9 games/s; LTO + `-march=native` 23.3–24.6;
  PGO + LTO + native 23.7–24.0 (same 200 games, 8 threads) → the bottleneck is algorithmic, not codegen.
  (Literature agrees gains are workload-dependent: PGO+LTO ≈ +12 % on SPEC [arXiv 1403.6997], LTO ≈ +3 %
  [Arm], and PGO+LTO can even regress [GCC bug 94369].)
* **Live decision time is not the bottleneck**: 1.5 µs per bid, 4.9 µs per tick (p99 59 µs) vs a 2,000 ms tick
  and ~4 ms snipe RTT. Live speed = network.

### 4.2 Plan — simulation throughput (for AWS volume)
1. **Warm-start the estimator** (biggest lever, est. 3–10× sim speed): start the grid from the previous tick's
   (dpc, k) at the smallest zoom, and skip the search entirely when the new observation is predicted exactly
   (the exact formula's error is ~0.04 units, so this is most ticks). Changes decisions slightly → must pass the
   gate (A vs A-warm, 10k games) before use; keep the old path behind a param (default = old).
2. **Decision-identical micro-optimizations**: price-sorted observations so the early-exit bound triggers sooner;
   cache `willing_fraction` per (price, k) inside one search; flatten `customers` into one array (fewer
   cache misses). Expected +20–40 %, no behaviour change (verify by identical shard bytes).
3. **More cores, cheaper**: Graviton c8g (up to +30 % vs c7g per AWS [c8g page]); Spot ≈ 60–90 % cheaper
   [runs-on tracker]; our runner already scales 11.8× on 20 threads and writes resumable shards.
4. **Allocator**: mimalloc helps allocation-heavy multithreaded code (lld 7.04 → 5.97 s in the mold paper),
   but results vary by workload [irreproducible-malloc note] → measure on the AWS box (LD_PRELOAD, no rebuild).
5. **Do not** spend time on PGO/LTO/-march for now (measured: no gain).

### 4.3 Plan — live bot latency (what decides snipes on Sunday)
1. Keep connections warm (already keep-alive; the TLS tunnel adds one handshake per connection, then ~0).
2. `TCP_NODELAY` everywhere (already on in the bot and the tunnel; Red Hat RT guide recommends it for small writes).
3. Measure RTT to the real server at the start (the sniper already estimates offset/RTT; preflight prints it)
   and keep the safety margin = f(RTT jitter) — rehearse with job 13.
4. Optional on a dedicated host: pin the sniper thread to a core and raise its priority (reduces jitter
   [Cloudflare]); busy-polling is not worth it for HTTP over the internet (saves µs, we live in ms).
5. Run the bot on the laptop as the rules require; close other heavy programs (the referee showed CPU load
   shifts snipe timing).

Sources: [Optimizing large applications (PGO+LTO on SPEC)](https://arxiv.org/pdf/1403.6997),
[Arm: GCC LTO uplift](https://learn.arm.com/learning-paths/servers-and-cloud-computing/gcc-lto/performance-uplift/),
[GCC bug 94369](https://gcc.gnu.org/bugzilla/show_bug.cgi?id=94369),
[Arm: C++ PGO workflow](https://learn.arm.com/learning-paths/servers-and-cloud-computing/cpp-profile-guided-optimisation/how-to-4/),
[AWS C8g](https://aws.amazon.com/ec2/instance-types/c8g/), [AWS C9g](https://aws.amazon.com/ec2/instance-types/c9g/),
[c8g spot tracker](https://go.runs-on.com/instances/ec2/c8g),
[mold paper (mimalloc in lld)](https://arxiv.org/pdf/2608.23228),
[Irreproducible malloc benchmarks](https://paper.dropbox.com/doc/Irreproducible-malloc-benchmarks--BW~~drKA3xsbBtf9XP2xtvSRAQ-xgvyGU2f6EJ14r5oqHrn5),
[Red Hat RT: TCP_NODELAY](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux_for_real_time/10/html/optimizing_rhel_for_real_time_for_low_latency_operation/improving-network-latency-using-tcpnodelay),
[Cloudflare: how to achieve low latency](https://blog.cloudflare.com/how-to-achieve-low-latency).
