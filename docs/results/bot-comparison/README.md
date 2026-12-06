# Every bot we have, compared (2026-12-05 evening, main eb888d1)

Sim only (ascending auction = the engine's cap auction, winner pays the runner-up's cap + 1), generated
40-store maps for 20 teams, sampled hidden settings, T = 500 known. All candidates are `workflow/champion.json`
+ their file in `workflow/candidates/`, so they share the champion's PLAYING (pricing, supply, estimators) and
the working-capital fix (`a1_wc_ticks` 2.4). Not run on the real server.

## The bots

| Bot | Auction (how it picks and bids) | PLAYING |
|---|---|---|
| **Champion** | A1 analytic value (haircut 0.19), 1st store: any, 2nd store only if < 1.5 x free slots better stores are left (`select_top_mult` 1.5); last 8 rounds any store (`second_fallback_rounds`); final shot reaches 0.5 x cap | champion |
| **Value bidder** | champion + cap = spendable x (V / V_best left)^3 (`cap_rel_gamma` 3), `select_top_mult` 6 | champion |
| **Bid M1 uniform** | 1st store as the champion, then only the top remaining stores; cap = min(V, budget / free slots) | champion |
| **Bid M2 global best** | the map's best store with the whole budget, then anything | champion |
| **Bid M3 top 2** | the map's two best stores (budget split by value), others only if both are lost | champion |
| **Bid M4 live top-3** (war / final snipe) | desirability re-ranked live by distinct rival teams per zone, caps on the top 3; *war* climbs with 2 shots, *final snipe* sends 1 — identical in the sim | champion |
| **C++ / Python baseline** | session-1 strategy: value with haircut 0.5, reserve 20k (identical policy in the sim) | defaults (no discount, buffer 0.1) |
| **Zoo aggressive** | baseline paying up to the full value, 5k reserve, always escalates | baseline |
| **Zoo passive** | wants one store, values it at 15 % | baseline |
| **Zoo undercut / premium** | baseline auction | fixed price 0.4 R / 0.85 R |
| **Zoo random** | random legal bids, prices and orders | random |
| **Zoo go** | the organizers' reference Go bot | fixed |

## 1. League: 4 000 games, 20 seats drawn at random from 13 distinct bots (~6 100 seats each)

`league.py`. Potential = customers per tick of the stores won (zone population / stores in the zone);
score / potential = how well the stores won are played.

| Bot | mean score | median | p10 | mean rank | top-3 | bottom-3 | 1 store | paid | potential | score / potential |
|---|---|---|---|---|---|---|---|---|---|---|
| **Value bidder** | **3 381 833** | 3 071 134 | **1 581 662** | **4.0** | **48.9 %** | 0.0 % | **6.9 %** | **28 792** | **412** | 8 251 |
| Bid M4 live top-3 | 3 042 242 | 2 699 269 | 1 141 144 | 5.4 | 40.2 % | 0.2 % | 16.5 % | 47 721 | 362 | 8 570 |
| Bid M1 uniform | 2 726 348 | 2 436 034 | 1 216 213 | 6.0 | 24.8 % | 0.0 % | 1.6 % | 56 046 | 331 | 8 317 |
| Bid M2 global best | 2 670 435 | 2 315 870 | 1 039 975 | 6.4 | 26.7 % | 0.2 % | 17.8 % | 56 031 | 332 | 8 243 |
| Bid M3 top 2 | 2 656 492 | 2 341 860 | 1 025 147 | 6.5 | 26.8 % | 0.3 % | 23.1 % | 54 619 | 330 | 8 229 |
| Champion | 2 338 048 | 1 980 267 | 787 686 | 7.6 | 18.5 % | 0.3 % | 31.0 % | 50 480 | 276 | 8 598 |
| Baseline (C++ / Python) | 1 340 491 | 1 121 024 | 461 732 | 11.1 | 2.5 % | 2.8 % | 83.5 % | 78 693 | 189 | 7 363 |
| Zoo passive | 1 224 080 | 1 026 266 | 482 927 | 11.4 | 1.9 % | 2.7 % | 100 % | 75 138 | 173 | 7 331 |
| Zoo aggressive | 1 202 199 | 992 780 | **2 013** | 12.6 | 4.7 % | 31.3 % | 47.7 % | 89 541 | 240 | 4 605 |
| Zoo premium | 481 994 | 342 396 | 88 496 | 14.7 | 0.3 % | 14.2 % | 83.1 % | 78 674 | 190 | 2 575 |
| Zoo random | 302 292 | 115 007 | 22 424 | 16.1 | 0.0 % | 34.8 % | 0 % | 29 365 | 301 | 992 |
| Zoo undercut | 109 275 | 2 159 | 2 014 | 17.9 | 0.0 % | 71.1 % | 83.7 % | 78 710 | 189 | 922 |
| Zoo go (reference) | 100 000 | 100 000 | 100 000 | 16.7 | 0.0 % | 37.4 % | 0 % (never wins a store) | 0 | 0 | 0 |

## 2. Paired: each candidate in place of two Champion seats (game-4-like field, 500 games, fresh seeds)

`docs/results/value-bidder/field_asc.py` (3 Champions, 6 baselines, 3 zoo aggressive, 8 bid-model seats).

| Candidate vs Champion | median [95 % CI] | p10 | better | zero-store seats | 1-store seats | paid |
|---|---|---|---|---|---|---|
| **Value bidder** | **1.603 [1.542, 1.646]** | **1.045** | **92 %** | 0 | 514 -> 65 | 53.5k -> 28.3k |
| Bid M1 uniform | 1.255 [1.208, 1.322] | 0.772 | 76 % | 0 | 514 -> 73 | -> 61.9k |
| Bid M4 live top-3 (war / snipe) | 1.201 [1.152, 1.257] | 0.659 | 66 % | **8** | 514 -> 435 | -> 59.2k |
| Bid M2 global best | 1.154 [1.089, 1.222] | 0.664 | 64 % | **12** | 514 -> 304 | -> 61.5k |
| Bid M3 top 2 | 1.080 [1.033, 1.137] | 0.618 | 58 % | **15** | 514 -> 465 | -> 61.0k |

Value bidder vs Champion on the standard `compare` fields (cap regime, 1 500 games): **1.381 [1.350, 1.404]**,
p10 0.98, better in 88 %; zoo 1.44, self 1.51, mix 1.44, smart9 1.40, smart18 1.20 (held-out medians).

## 3. What the numbers say

1. **The auction decides the ranking.** Every bot built on the champion plays its stores equally well
   (8 200-8 600 per unit of potential; baselines 7 400, zoo 900-7 300). The ranking among ours follows the
   potential of the stores won: Value bidder 412, M4 362, M1-M3 ~330, Champion 276.
2. **Value bidder is the best bot we have**: the best stores for about half the price (28.8k vs 48-56k), almost
   always two stores (1-store 6.9 %), never zero, the best tail (p10 1.58M in the league, 1.05 paired). It stays
   ahead when 9 rivals copy it (x1.22, `docs/results/value-bidder`).
3. **The Champion is the weakest of ours**: it ends with one store in 31 % of its seats. Its selection waits for
   better stores that others then take; the second-slot fallback only partly repairs it.
4. **The bid models (M1-M4) beat the Champion but carry a DNQ risk**: M2-M4 target only the top 1-3 stores
   and lose all of them in some games (8-15 zero-store seats of 1 000 paired; 0.2-0.3 % in the league). M1
   is the safest of them (0 zero-store, 1.6 % one-store) but pays the most.
5. **The rest are sparring partners, not contenders**: zoo aggressive overpays (p10 = 2k: it spends its cash on
   the auction), undercut / premium price themselves out, the reference Go bot never wins a store (it bids 30 %
   of the balance it reads from tick events, which is 0 during the auction).

## 4. Limits and next steps

* Sim only. Live, the final shot must land before the deadline: UI game 5 at 8x speed (1.25 s rounds) shows our
  bots' single final shots missing rounds while early +1 bidders took top stores for 1-2. Run the auction at 1x
  in the dashboard, and the real-server referee (`arena.evaluate --rule paired`) before any champion change.
* M4 war vs final snipe and C++ vs Python baseline differ only live; this sim cannot separate them.
* The opponents on competition day are unknown; the league averages over our own pool.

**Recommendation:** Value bidder is the strongest and the safest candidate for the champion; confirm it live
(1x speed, real-server referee) and let MATEI review it (bidding is his area).
