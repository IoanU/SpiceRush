# Strict improvement loop on the final-like field (2026-12-04)

Harness: `bots/learn/loop_final.py` — 20 teams, ~40 stores, 2 per team, SEQUENTIAL, sampled hidden
settings, 15 of our seats (rotating variants) + 5 zoo rivals; ratios = score / champion-baseline median in
the same game. Rule: tune on seeds OFF=0 (200 games) → validate on fresh seeds OFF=50000 (300 games):
keep only if median ≥ +2 % vs the current best and worst decile (p10) not worse by > 0.02.
All 27 hypotheses with numbers: `hypotheses.jsonl`. Final params: `a_plus.json`.

## Hypotheses that reached validation

| Change | Tuning (200 games) | Fresh seeds (300 games) | Verdict |
|---|---|---|---|
| **Supplier premium cap 6** (was 3) | 1.187 vs 1.180 | **1.261 / 0.834 vs 1.228 / 0.820** | ✅ +2.7 %, p10 +0.014 |
| Bid less (a1 haircut 0.14) | 1.225 vs 1.213 | 1.266 / 0.798 vs 1.224 / 0.824 | ❌ worst decile −0.026 |
| More working capital (a1_wc_cycles 1.0) | **1.264** vs 1.195 | 1.258 vs 1.270 | ❌ tuning win vanished |
| Hold price at max until first stock | 1.212 vs 1.180 | 1.228 vs 1.228 | ❌ no effect |
| Stock buffer 0.45 | 1.162 | 1.197 vs 1.224 | ❌ |
| Minimum order 1 unit | 1.152 | 1.245 / 0.797 vs 1.224 / 0.824 | ❌ worst decile |

Rejected at tuning (21): haircut 0.10/0.27/0.40, reserve cash 15k/60k, working capital 0.25, buffer 0.15,
premium 1/10, explore 0/12 ticks, min order 15, discount 3/6, wait for cheap late stores, must-win at 3/10
rounds left, cancel trick off, end-game front-loading off, re-estimate every 2 ticks, cash buffer 8k.

## A+ = combo A + `price_discount_long = 4` + `max_supplier_premium = 6` — third seed block (OFF=90000, 300 games)

| Game length / field | A (median / p10) | A + discount 4 | **A+** |
|---|---|---|---|
| 500 ticks | 1.047 / 0.691 | 1.186 / 0.766 | **1.208 / 0.774** |
| 150 ticks | 1.147 / 0.825 | 1.142 / 0.823 | **1.151 / 0.833** |
| 50 ticks | 1.325 / 1.075 | 1.330 / 1.078 | **1.334 / 1.096** |
| 500 ticks, 10 zoo rivals | 1.054 / 0.654 | — | **1.175 / 0.710** |
| 500 ticks, 16 teams | 1.059 / 0.661 | — | **1.184 / 0.722** |

Zero-store games: none for any variant. The premium cap adds only +1.9 % over the discount alone on this
block; per game vs A it slightly trails the discount alone (1.160 vs 1.164) → ship it only with the
discount and drop it first if the real-server referee disagrees.

## Lessons
1. The tuned auction (M7) sits on a flat optimum: bid level, reserve and patience changes were noise or
   hurt the worst games.
2. 40 outposts for 20 teams × 2 = no free leftovers: waiting for cheap late stores and moving the must-win
   guard both lose.
3. With 20 teams supplier capacity is contested: a slightly larger premium after stuck orders helps; 10 overpays.
4. Two tuning "wins" (+5.8 %, +3.4 %) failed on fresh seeds or in the worst games — why two seed blocks matter.

Caveats: the sim auction is a sealed cap model (live: ascending with last-second sniping); zoo rivals are not
the real teams. The real-server referee decides.
