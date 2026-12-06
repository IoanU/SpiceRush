# VB-12 proposal for Ioan (from X): a measured, later final bid + insurance

> **Naming:** Ioan's VB-12 on main is `value_bidder_split` (VB-11 + supplier split 0.03, playing phase). This proposal is an
> **auction-timing add-on to it**: candidate `value_bidder_vb12` = `value_bidder_split` + the timing params below
> ("VB-12 + X timing"). The timing params only act in the live bot (the engine sim's auction has no clock), so every sim result
> of VB-12 is unchanged by them; the evidence for them is the real-server tests in section 10.

Status (2026-12-06, X): implemented on branch `vb12` and merged to main with every new param default off; candidate `workflow/candidates/value_bidder_vb12.json`. **Champion unchanged** - a switch needs the team's approval. Earlier status: proposal + models. Base: Ioan's VB-12 (`workflow/candidates/value_bidder_split.json`; the tests in section 10 ran on the VB-11 base, which has the same auction). Nothing here changes the
champion; every new param is default off.

## 1. The question (team chat, 00:56)
> X: does it make sense to add a parameter for the window in which the bot sends "the last bid"?
> ioan: yes, so it snipes; take it from Bid M4 final snipe, it has a mechanism to estimate the window.

Follow-up ideas from the user: measure the server latency by bidding first (probe bids), fit a distribution to the measured
values and aim at its left tail, so our last bid lands as late as possible but still before the close.

## 2. What the bot does today (engine/bot/sniper.cpp)
- The window **is already a parameter set**: `snipe_min_margin_ms` (30), `snipe_max_margin_ms` (400), `snipe_safety_ms` (25),
  `snipe_attempts` (VB-11: 1). M4 "final snipe" uses the same sniper; its "window estimation" is the shared `ClockSync`.
- Fire time = `endsAt - offset - margin`, with
  - `margin = clamp(2 x p90(RTT) + safety, 30, 400)`: **2 round trips = ~4 one-way latencies**, while a bid only needs one;
  - `offset` = the **conservative** server-clock bound (`hi`) whenever the bounds are within 150 ms or fewer than 2 round
    openings were seen: the bot fires up to the whole clock uncertainty early.
- Result in the real trial games (docs/results/trial3): our shots went out **0.4-1.3 s before the close**; the winning rival
  snipers bid **0.07-0.2 s** before it. A shot at T-1.2 s got a later rival bid in 12 of 16 silent rounds (game 2); at T-0.4 s in
  1 of 5. The 500 ms cooldown + 250 ms broadcast delay mean we can never answer a bid that lands after ours.

## 3. Why later helps, and where it stops helping
Two kinds of late rivals:
- **Reactive bidders** (see our bid on the broadcast, then answer): they need broadcast (0-250 ms) + their reaction + latency.
  **A later shot removes them.**
- **Blind late snipers** (fire at T-0.07..0.2 s whatever we do): timing cannot beat them; only the amount can (game 3: 2 of 4
  silent rounds). VB-09..11 already pay more for good stores, which is the answer to those.

The cost of firing late: **missing the close** (the bid arrives after `endsAt` and is ignored). For a must-win / never-DNQ round that
can mean 0 stores = disqualification, so the safety level must depend on the round.

## 4. Measuring the latency: probe bids
The server path of a real bid can be measured without committing anything:
- **Probe = an invalid bid** (amount <= current high, or on a store we led): rejected (400) by the same handler as a real bid
  -> its round trip is the real bid round trip.
- The rate limit counts rejected bids too (`AuctionBidFilter`: 429 + `retryAfterMs`, cooldown 500 ms). So:
  - at most ~2 probes per second per team, and every probe blocks a real bid for 500 ms -> **stop probing >= 500 ms + lead
    before the close of a round we want**;
  - a probe sent < 500 ms after the previous one gets `429 retryAfterMs = 500 - (server time between their arrivals)`:
    that is a **server-clock measurement** of the arrival gap -> one-way jitter and a tighter clock offset than the 1 s
    `Date` header.
- Probe in the rounds we do not care about (most of the 40) and early in the ones we do -> 10-40 samples before the first
  important close.

## 5. Model results (the engine sim has no clock, so these are Monte Carlo models; scripts in this folder)
### 5.1 How late? (`timing_model.py`, calibrated on trial 3; P(keep) = we were the highest and nobody answered or we missed)
| one-way latency / clock uncertainty | lead 1.3 s (today) | 400 ms | 250 ms | 200 ms | 150 ms | 100 ms |
|---|---|---|---|---|---|---|
| 40 ms / 60 ms | 0.55 | 0.58 | 0.83 | 0.92 | **0.98** | 0.997 |
| 80 ms / 120 ms | 0.55 | 0.65 | 0.90 | **0.96** | 0.98 (miss 0.3 %) | 0.97 (miss 2.5 %) |
| 150 ms / 200 ms | 0.55 | 0.78 | 0.95 (miss 0.5 %) | **0.96** (miss 1.6 %) | 0.95 (miss 4.8 %) | 0.87 (miss 13 %) |
The best lead is ~150-250 ms, and it depends on the latency -> it must be **measured**, not fixed.

### 5.2 Measured quantile vs today's rule (`probe_quantile.py`, K = 10 probes, lognormal latency with 2 % spikes)
| latency / clock | today's rule | normal fit, z 1.64 | normal fit, z 2.33 | log-normal fit, z 2.33 | log-normal, z 3.09 |
|---|---|---|---|---|---|
| 40 / 60 ms | keep 0.85 (miss 0 %) | 0.97 (miss 2.6 %) | **0.98 (1.8 %)** | **0.98 (1.4 %)** | 0.97 (0.9 %) |
| 80 / 120 ms | 0.70 (0.1 %) | **0.95 (3.3 %)** | 0.95 (2.3 %) | 0.92 (1.3 %) | 0.83 (0.6 %) |
| 150 / 200 ms | 0.83 (2.1 %) | 0.86 (4.5 %) | 0.82 (3.0 %) | 0.74 (1.4 %) | 0.64 (0.6 %) |
- The user's rule (fit a distribution to the measured latency, aim at the left side of the window = a high quantile of the
  latency) **beats today's rule by +12-25 points of P(keep)** at low and medium latency, and is about equal at high latency.
- Latency is right-skewed: fit the normal to **log(latency)** to bound the tail; a plain normal under-estimates spikes.
- No single z is best: low z keeps more contested stores, high z misses fewer. -> **two levels**: an aggressive z for normal
  rounds and a safe one for must-win rounds.

## 6. VB-12 = VB-11 + these params (all default off = today's behaviour)
| param | meaning | proposed |
|---|---|---|
| `snipe_probe` | send probe bids (invalid amounts) to measure the bid path; stop >= cooldown + lead before a wanted close | true |
| `snipe_probe_max` | probes per round / per game | 2 / 40 |
| `snipe_lead_model` | `rtt` (today) or `quantile`: lead = clock_unc/2 + exp(mu + z x sd) of the log one-way latency | quantile |
| `snipe_lead_z` | z for normal rounds | 1.64-2.33 (tune) |
| `snipe_lead_z_mustwin` | z when the round is must-win / never-DNQ / last free slot | 3.09 |
| `snipe_lead_min_ms`, `snipe_lead_max_ms` | hard bounds | 60 / 400 |
| `snipe_clock_mid` | use the midpoint of the clock bounds (not the conservative hi) once the 429 measurements narrow them < 100 ms | true |

## 7. Test plan (in order)
1. **Unit tests** (engine/tests): the quantile lead, the probe cutoff (no probe within cooldown + lead of a wanted close), the
   must-win z. Champion byte-identical with the params off.
2. **Local real-server games with injected latency**: run the game server behind a small TCP proxy that adds 40 / 80 / 150 ms
   one-way delay with jitter; play 8+ paired referee games VB-12 vs VB-11 per latency. Count: missed closes (bid after
   `endsAt`), stores won, zero-store seats, score. Accept only with 0 extra zero-store seats.
3. **Rival behaviour check**: add a reactive rival to the zoo (answers our bid within 250 + 100 ms) to measure the gain
   directly (today's sim cannot: its auction has no clock).
4. **Before round 1 of the competition**: measure the real RTT to the competition server (first rounds of round 1 = probes),
   and pick z from section 5 for that latency. Between rounds: re-check the miss count in the logs.

## 8. Risks
- A missed close on a must-win store = possible DNQ -> the safe z for must-win rounds and the lead floor are mandatory.
- Probes spend cooldown: never probe within cooldown + lead of a close we care about.
- Organizer rules: the rate limit allows it, but spamming rejected bids may look like abuse -> keep it to a few probes, ask the
  organizers if in doubt.
- The models are calibrated on ~20 trial rounds; the injected-latency games (step 2) are the real test.

---

## 9. Implementation (branch `vb12`) - all default off, champion unchanged
| param | default | VB-12 candidate | what it does |
|---|---|---|---|
| `snipe_attempts` + `snipe_insure_full` | 1 / false | **2 / true** | **insurance** (section 11): a first bid with the full final amount ~cooldown + RTT before the final shot; the final shot only if outbid meanwhile |
| `snipe_lead_model` | 0 | 1 | final-shot lead = exp(mu + z sd) of log(one-way = bid RTT / 2; probes + real bids) + clock term + **p99 of our own send lag** |
| `snipe_lead_z` / `_mustwin` | 2.33 / 3.09 | 2.33 / 3.09 | must-win round = the policy's floor equals its cap -> the safer z |
| `snipe_lead_min_ms` / `_max_ms` | 60 / 400 | 60 / 400 | clamp |
| `snipe_clock_mid` / `_max_ms` | false / 100 | true / 100 | midpoint of the clock bounds once narrower than 100 ms (+ min(clk/2, z clk/sqrt 12) in the lead) |
| `snipe_probe` | false | true | probe bids: amount 0 while nobody has bid (rejected by the `@Min(1)` validation, 400) or = the high (`BID_TOO_LOW`); never accepted |
| (probe thread) | - | - | probes run on **their own thread and HTTP connection**: they only feed latency samples and never hold the thread that decides and sends the final shot |
| `snipe_probe_max_round` / `_game` | 2 / 40 | 2 / 40 | caps |
| `snipe_probe_window_frac` / `_stop_ms` | 0.7 / 3000 | 0.7 / 3000 | a probe must be back (p99 RTT) before start + 0.7 x round length |
| `snipe_probe_block_ms` / `snipe_probe_need` | 1500 / 8 | 1500 / 8 | rounds we do not want are probed first (free); a wanted round only while < 8 samples exist and a 1.5 s spike + cooldown still ends before its final slot (the server's cooldown is per team) |
| (clock ping guard) | 300 ms | 3 x slowest RTT (300-2500) | with lead_model 1 the clock ping is never sent that close to a bid (on a 700 ms network a ping ate the final slot) |

Logs (for audits): every probe (also timeouts), every final shot (sent instant, believed lead, clock offset, RTT, answer), and every
wanted shot that never left with its cause: `late_want` (the policy made it biddable after its slot), `busy` (thread inside a
request), `timing`, `late_send`, `repeat` (a later attempt after one already left - not a miss).
Tests: ctest 15/15, incl. quantile lead, params, a probe stuck 2 s does not delay the final shot, insurance (full amount, no second
shot when still leading; outbid -> the final shot answers above the rival, in time). Note: the sniper tests are wall-clock tests;
one insurance run failed once while a 20-bot sweep loaded the machine and passed 21 times in a row after.

## 10. Results
### 10.1 Is a probe bid of 0 safe?
| request | n | answer |
|---|---|---|
| probe, amount 0 | 1700+ (sweep games) | **400, rejected every time** |
| probe, amount = high | 2 (smoke) | BID_TOO_LOW |
| real bids rejected by the rate limit because of a probe | | **0** |
The 0 bid is rejected by validation before the auction logic: never accepted, same HTTP path and rate limiter (~1 ms faster than a
real bid at the server; real bids feed the same latency sample).

### 10.2 Fixed latency 80 ms one-way, 4 paired games VB-12 (no insurance yet) vs VB-11 (`latency_proxy.py 8189 8089 80`)
Final shot lead p10/median/p90 193/268/395 ms (VB-11 389/394/400); 0 late shots for both; outposts 16 vs 16; mean score 32 397 vs
31 112; referee x1.017 [0.831, 1.258], INCONCLUSIVE. Landing later also means arriving after other snipers more often: more of our
shots were answered BID_TOO_LOW (32 % accepted vs 70 %), with no outpost lost here.

### 10.3 How the measurements were made exact (audit)
- `latency_proxy.py shared SEED`: ONE random network per game for every team (median U[10, 300] ms, log-sigma U[0.2, 0.8], spikes
  1-5 % x U[2, 5]), a new draw each game -> variants compared on identical conditions, the network unknown to the bots.
- Ground truth: the proxy sits on the server's machine and logs the instant each bid is handed to the server; joined on team
  (from the reply to the bot's own `GET /teams/me`), round and amount. The bot's believed lead is NOT used: its clock estimate was
  65-130 ms off in these tests.
- `audit.py` (independent of `sweep.py`) checks every game. Over the audited games: every final shot matched its real arrival
  (742/742 in the first 3), 0 unlogged bids except one probe that timed out (now logged), 0 accepted probes, 0 rate-limit hits, the
  server's late answers agree with the true arrival both ways, every store won is explained by a logged accepted bid at that price.
- Problems the audit found and fixed before these numbers: a probe in a 2.2 s spike held the shot thread (-> own thread); the
  clock ping did the same on slow networks (-> guard); same-amount bids of several teams were joined to the wrong seat (-> team
  join); `ROUND_CLOSED` / `NO_OPEN_ROUND` are late answers too; a late bid that is also too low answers `BID_TOO_LOW`.

### 10.4 Timing sweep on random networks - final (12 games, real server, 4 s rounds)
Setup: 6 timing variants x 3 seats + 2 zoo_aggressive per game, seats shuffled per game, VB-11 base for every variant (same
auction policy), one random network per game shared by all teams. The 12 networks drawn (one-way median / log-sigma / spikes):
104/0.40/1.9 % x3.6, 44/0.39/3.6 % x3.1, 172/0.51/4.6 % x4.0, 201/0.27/4.8 % x2.3, 54/0.27/4.3 % x2.6, 128/0.37/1.2 % x4.2,
114/0.22/1.0 % x3.5, 186/0.42/3.1 % x3.9, 229/0.63/4.5 % x2.9, 101/0.71/2.6 % x4.9, 284/0.26/4.8 % x3.0, 286/0.41/3.6 % x3.8.

| variant | final shots | late (true arrival after the close) | worst late | true margin p10 / median | wanted shots never sent (`timing`) | stores lost to timing | stores won / 36 seats |
|---|---|---|---|---|---|---|---|
| VB-11 timing (today) | 528 | 20 (3.8 %) | 1932 ms | 168 / 367 ms | **15** | 0 | 48 |
| z 1.0, min 30 | 598 | 24 (4.0 %) | 789 ms | 58 / 210 ms | 0 | 0 | 54 |
| z 1.64 | 570 | 17 (3.0 %) | 1084 ms | 89 / 277 ms | 0 | 0 | 50 |
| **z 2.33 (VB-12 lead)** | 555 | 12 (2.2 %) | 477 ms | 112 / 307 ms | 0 | **2** | 45 |
| z 3.09 | 522 | 15 (2.9 %) | 3053 ms | 134 / 331 ms | 0 | 0 | 51 |
| z 2.33, min 100, max 600 | 584 | 9 (1.5 %) | 3140 ms | 134 / 370 ms | 0 | 0 | 40 |
- "Stores lost to timing" = a late shot of ours was above the price the store was sold at, to someone else: a store we would have
  won. Most late shots would not have won anyway.
- **No timing rule reaches 0 late shots**: 1-3 s spikes beat every lead, and a shot whose HTTP call timed out (2 s) can still
  reach the server up to 3 s late. A higher z or floor only lowers the rate (z 2.33/min 100: 1.5 %), at the price of firing earlier.
- **VB-11 timing left 15 wanted shots unsent**: its clock ping held the shot thread on slow networks (fixed by the ping guard,
  section 9; 0 in every VB-12 variant).
- Stores / score per variant differ by +-15 % between variants with the same auction policy: noise of 3 seats x 12 games, not a
  timing effect; this sweep measures timing, not strength.
- Audit (`audit.py`, `audit_shared12.txt`): 3357/3357 final shots matched to their true arrival; the audit and the sweep table
  (`sweep_shared12.txt`) agree on every count; 0 accepted probes in 3996; 0 rate-limit hits; endsAt never moves (1 round with a
  1 ms rounding difference); 2 probes that timed out were not logged (fixed since).

## 11. Insurance: never lose a round to a late final shot
- **Insurance bid**: the first of 2 attempts, ~cooldown (500 ms) + slowest RTT before the final slot, already carrying the full
  final amount (the policy's floor / jump / shot), not high + 1.
- **Final shot**: late as in section 9, sent **only if we were outbid meanwhile**. If nobody outbids the insurance, nothing is sent
  and nothing can be late.
- A round is lost to timing only if the insurance itself is late (a > ~1 s spike) AND the final shot is late too.
- Cost: our full bid is visible ~1 s before the close, so reactive rivals can answer it; the final shot then answers them, after the
  cooldown. Next step: the same random-network sweep with insured variants (VB-12 insured vs VB-11 vs VB-12 without insurance),
  counting rounds lost to a late arrival (target 0) and stores / score.

## 12. Open items
1. Insured sweep on random networks (section 11) -> confirm 0 rounds lost to timing, then pick z with a small safety margin.
2. Measured RTT/2 assumes a symmetric path; on the real competition network the upload may be slower than the download. The
   insurance covers it; the first rounds of the competition give the real samples.
3. Champion switch to VB-11 / VB-12: team decision + a live check when possible.

## 13. How to take it and test it (for Ioan)
Everything is on `main` (code, candidate, scripts). All new params default off: the champion and your `value_bidder_split`
play exactly as before; only `value_bidder_vb12` turns them on.

**1. Get it**
```
git pull origin main
```
- Candidate: `workflow/candidates/value_bidder_vb12.json` = your VB-12 (`value_bidder_split`) + the timing params (section 9).
  The insurance amount `snipe_insure_cap_frac` is still being chosen (section 14); until then it is 0.
- Code: `engine/bot/sniper.{hpp,cpp}` (probes, quantile lead, insurance), `engine/bot/runtime.cpp` (param parsing).
- Bot spec for any candidate: `python docs/proposals/vb12/spec.py value_bidder_vb12 [--ref main] [--params-only]`.

**2. Unit tests**
```
cmake --build engine/build -j 8 && (cd engine/build && ctest)       # 15/15; sniper tests: test_engine_bot_clock
```

**3. Real-server paired test vs your VB-12** (local game server on :8089)
```
cd bots
uv run python -m arena.evaluate --rule paired --games 4 --server http://127.0.0.1:8089 \
  --candidate "$(python ../docs/proposals/vb12/spec.py value_bidder_vb12)" \
  --champion  "$(python ../docs/proposals/vb12/spec.py value_bidder_split)"
```
The arena builds `spicebot_cpp` from the git ref in the spec (`cpp@main`), so no manual build is needed.

**4. Same test with network latency** (the part that matters for timing; on localhost the latency is ~3 ms)
```
python docs/proposals/vb12/latency_proxy.py 8191 8089 shared 1 arrivals.jsonl   # one random network; or: 8191 8089 80 = fixed 80 ms
# then the command from step 3 with --server http://127.0.0.1:8191
```

**5. Our audited sweeps** (several variants + other players, random network per game, true arrival times)
```
cd bots
SWEEP_SET=field SWEEP_TICKS=100 uv run python ../docs/proposals/vb12/sweep.py http://127.0.0.1:8191 12 4 main ../arrivals.jsonl
python ../docs/proposals/vb12/audit.py ../arrivals.jsonl <run dirs printed by the sweep>
```
The sweep starts its own proxy per game (port of the URL) and refuses to run if it cannot (a stale proxy on the port).

**6. Simulator UI** (branch X): preset "Timing A/B: ★ VB-12 vs VB-11 + GOAT". In the engine sim the timing params do nothing
(its auction has no clock), so sim results of `value_bidder_vb12` = `value_bidder_split`.

**7. Live bot** (competition): the same params through the normal runtime
```
engine/build/spicebot_cpp --server <url> --api-key <key> --policy auction_a1 \
  --params "$(python docs/proposals/vb12/spec.py value_bidder_vb12 --params-only)"
```
The bot logs every probe, final shot (sent instant, believed lead, RTT, answer) and every wanted shot that never left
(`skipped_shot` + cause) in its jsonl: check them after the first rounds.

## 14. In progress
- Insurance amount: the plain insurance bid was only ~0.55 x the final price (placed ~1 s early on a lower high), so a rival outbid
  it and the late answer was needed anyway. `snipe_insure_cap_frac` places it at floor + frac x (cap - floor). Real-server test
  running now with other players in the field (VB-11, VB-10, VB-09, VB-07, champion, champion_matei, zoo_aggressive,
  zoo_undercut) and 100-tick games: your VB-12 vs X timing without insurance vs insurance 0.5 vs 1.0 - stores lost to late
  bids, first-bid strength, price paid per store, score. The candidate gets the chosen value afterwards.
