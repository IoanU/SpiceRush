# Trial game 3: uncontested bids (A) and coordinated startup supply (B)

Source: `20261205-193828-game5-Game-3-Standard-40-second-draw.zip` (server DB export: auction_bids, contracts, sales,
team_results). No Team D 1 bot logs were available, so the internal caps and floors per round are reconstructed from the
config, not read from logs. Code: commit 7624aad on `matei` (all new params default off; the champion is unchanged).

## 0. Data reconciliation

* `teams_by_tick.csv` has 501 rows (ticks 0-500). The t=500 row is written BEFORE the last tick is processed. D1 shows
  2 210 073 there vs 2 216 313 final, the gap being that tick's revenue (+10 386).
* `db/team_results` revenue = sum of `db/sales` revenue (D1 4 526 517, B2 7 264 516).
* Final score = balance + inventory value + contract refund. B2: 2 873 152 + 2 774 + **53 008 refund** = 2 928 934.
  D1: 2 212 950 + 3 363 + 0.

## 1. Verified facts (DB)

| | D1 | B2 |
|---|---|---|
| Auction | Lamplight 44 258 (lost to B2 70 400 sent 0.21 s before close), Camel **37 525 sole bidder** (round 35), Drywell **13 000 sole bidder** (round 40) | Lamplight 70 400, Ginger 16 020 (sent 0.19 s before close) |
| First contracts | Drywell tick 1: 49/tick x 50 ticks @19 = **46 550**, +900. Camel: first contract **tick 22**, 5/tick | tick 0: **3-tick** contracts on both stores (78 and 142/tick) |
| First sale | Drywell tick 3, **Camel tick 24** | both stores tick 2 |

## 2. A: "small bid when nobody else has bid" — rejected by the data

Path: `bid_cap` (A1 value, must-win / second-fallback raise it) → `final_floor` (= cap x `final_frac_mustwin` 0.5 when
must-win) → runtime `feed_sniper` refreshes cap and floor on every auction update → `Sniper::fire` sends one shot
(`snipe_attempts` 1) = min(cap, max(high + J, floor)). On a silent round high = 0, so the floor is sent in full: Camel
37 525, Drywell 13 000.

Implemented `floor_only_contested` (floor only when a rival bid is visible; cap unchanged), with a doctest.

**Late counter-bid risk** (all three trial archives, our own bids excluded): rounds still silent at our shot time.

| shot sent at | game 2 (Standard 40) | game 3 (Standard 40) |
|---|---|---|
| T-1.2 s | 12 of 16 silent rounds got a later rival bid; amounts 2 … 42 702 (median ~23k) | 2 of 4: 13 146, 16 020 |
| T-0.4 s | 1 of 5 (22 298) | 2 of 4: 13 146 (0.12 s), 16 020 (0.19 s) |

* Whether a store is uncontested **cannot be observed** at shot time. The rivals' snipers bid 0.07-0.2 s before the
  close. The 500 ms per-team cooldown and the round-trip leave no room for a reactive second shot. So the
  "initial bid + final reaction" variant is not feasible against these bots.
* Our D1 shots went out at T-0.4…1.3 s. With A, D1 would have bid ~J (1.5-3k) and lost the store to any late bid above
  that. In game 3 that means 2 of the 4 silent-at-shot rounds. The 37 525 floor beats ~90 % of the observed late bids.
* EV per silent round ≈ saving (~35k on Camel) − P(late bid in (J, floor]) (0.2-0.5) x value of one of two stores
  (~1M of a ~2.2M score) ≈ **−165k … −465k**. A is EV-neutral only if P < ~3.5 %.
* The sim cannot test A (the cap regime charges the runner-up's cap; no late snipers): `floor_only` gives 1.000 in
  every screen. **Recommendation: reject; keep the floor.** A possible refinement, not done: cap the floor at a high
  quantile of the observed late-sniper bids instead of 0.5 x the must-win cap (only ~16 data points so far).

## 3. B: coordinated startup supply — confirmed, large

Mechanism (baseline): stores are planned in order. The first store's long contract (50 ticks prepaid) takes the cash.
Then `cash_shrink_qty` gives the second store only what is left (5/tick). The champion reproduces it **systematically
in the sim** (`startup_diag.py`, 356 two-store teams, paired):

| | baseline (champion) | `startup_reserve` + `startup_short_d` 8 |
|---|---|---|
| 2nd store first sale tick: median / p90 | **23 / 39** (game 3: Camel 24) | **2 / 5** |
| gap between the two stores (median) | 20 ticks | 0 |
| revenue in the first 50 ticks (median) | 338k | **528k (+56 %)** |
| stockout share, ticks <= 50 | 21 % | 8 % |
| min cash, ticks <= 30 | 2.0k | 2.2k |

Params (default off):
* `startup_reserve`: before ordering for a store, keep the other stores' uncovered startup need. It is valued at the
  cheapest list price x the planned duration. When cash cannot cover every store, the reserve is shared in proportion
  to need, which is not an equal split.
* `startup_short_d`: while cash cannot fund long contracts (`contract_cap`) for every store's uncovered need, new
  contracts are capped at d ticks. It returns to long contracts automatically once cash allows.
* `startup_short_until`, `startup_short_always`: diagnostics only.

Screening (200 games/field x zoo/self/mix, paired, identical auctions; EV per game):

| variant | 100k | 60k | 40k start cash |
|---|---|---|---|
| reserve only | +1.5 %, EV +54k | +1.6 %, +64k | +0.7 %, +21k |
| short 3 | **−4.1 %, EV −339k, p10 0.64** | −3.4 % | −3.0 % |
| short 5 / 8 / 12 | +3.8 / **+4.5** / +4.5 % | +4.2 / +4.6 / +4.8 % | +2.0 / +2.4 / +2.3 % |
| reserve + short 3 / 5 / 8 | −3.8 / +4.0 / **+4.5 %, EV +206k** | −3.2 / +4.0 / +4.7 % | −2.9 / +2.0 / +2.4 % |
| short 8 only before tick 20 / 50 | +3.6 % / +4.6 % (all of the gain) | | |
| short contracts all game (8 / 12 / 20) | −2.2 % / +1.1 % / +2.3 % | | |

* **3 ticks is too short.** Each contract starts one tick after submission, and at d = 3 that leaves 2 delivering ticks
  per prepaid order. The bot reorders constantly, and the effect is more stockouts and higher premiums. B2's 3-tick
  contracts are **not** worth copying for this bot.
* The gain is a startup effect: 80 % of it comes before tick 20 and all of it before tick 50. Short contracts all game
  are worse (−2.2 % at 8).
* The cancel trick (refunds of long contracts) is still worth +1.4 % (ablation `no_cancel_trick`).

Confirmation (fresh seeds, 600 games/field = 1 800 pairs per scenario):

| scenario | short 8 | **reserve + short 8** |
|---|---|---|
| champion, T~500, 100k | median +4.8 %, mean +5.5 %, EV +203k, better 87 %, p10 0.989 | **median +5.0 %, mean +5.7 %, EV +209k [+196k, +223k], better 88 %, p10 0.992** |
| champion, 40k start cash | +2.3 %, EV +68k | +2.3 %, EV +71k |
| champion, 250 ticks | +2.7 %, EV +53k | +2.9 %, EV +60k |
| champion, 1000 ticks | +4.3 %, EV +423k | +4.5 %, EV +442k |
| value bidder, T~500 | +4.8 %, EV +225k | +4.9 %, EV +232k, p10 0.998 |

Zero-store outcomes: +0 in every run (B does not touch the auction).

## 4. A+B

A has no effect in the sim, so A+B = B there. Live, A is rejected (section 2), so no A+B is proposed.

## 5. Live confirmation (local real server, dedicated port 8091, build from commit 7624aad)

Scenario `final-500-r5` (`docs/results/trial3/scenarios_live.json`): 20 teams, 500 ticks, 5 s auction rounds,
4 maps. Candidate (2 seats) = champion + `startup_reserve` + `startup_short_d` 8; champion (2 seats); both built from
7624aad; the rest are zoo and research bots. Report: `workflow/reports/trial3-su_both8-live-20261205-214848-3e2f5695.md`.

| game | candidate seats | champion seats | candidate mean / champion mean |
|---|---|---|---|
| 1 | 4 039 156 / 2 842 071 | 3 381 484 / 2 880 211 | +9.9 % |
| 2 | 4 326 578 / 3 401 788 | 3 578 156 / 3 275 394 | +12.8 % |
| 3 | 3 838 898 / 3 600 577 | 5 922 076 / 2 367 782 | −10.3 % |
| 4 | 3 994 367 / 3 823 244 | 3 151 967 / 2 124 631 | +48.2 % |

Paired ratio (median) **1.113, 95 % confidence interval [0.897, 1.482]** over 4 games: same direction as the sim, but not
significant with 4 games. Worst seat: candidate 2 842 071 vs champion 2 124 631. Zero-store 0/0, errors 0/0.

## 5b. Recommendation

* **B (`startup_reserve` + `startup_short_d` 8): adopt.** The sim gives +5.0 % median and expected value +209k/game
  over 1 800 pairs per scenario, at every length, cash level and on both bases. Live: 3 of 4 games better and a higher
  worst seat. It is not applied to the champion yet; adopting it needs the humans' approval.
* **A (`floor_only_contested`): reject.**

## 6. Reproduce

```
cd bots
START=1200000 uv run python ../docs/results/econ-verify/screen.py 600 champion '{}' su_short8 su_both8 su_short12 su_reserve
uv run python ../docs/results/econ-verify/startup_diag.py 60 '{"startup_reserve": true, "startup_short_d": 8}'
python3 -I <trial scripts>   # late-bid analysis: docs/results/trial3/late_bids.py <unzipped game dirs>
PORT=8091 bash scripts/run-server.sh &   # then arena.evaluate with docs/results/trial3/scenarios_live.json
```

Not covered: congested supply (no sim override for supplier capacity was used); maps chosen by store volume (the sim
maps vary, but they were not stratified); bot-side logs of D1.
