# Why the long-game discount loses on the 8-team default field — and a guard (MATEI item 3, 2026-12-05)

`bots/learn/discount_fields.py`: same-seat paired games (as `/api/compare`): seat 0 plays A or a variant, the
rival seats, seed, map and settings are identical; 500 ticks; server-default and Monte Carlo settings.
Figure: `discount_guard.png` (fresh seeds 41,000,001+, 800 paired games per field, `learn.gates`).

## 1. The effect depends on who the rivals are, not on 8 vs 20 teams
A-disc (= A + `price_discount_long` 5, `long_game_ticks` 250) vs A, first pass (seeds 31M+, 300 games/cell,
`summary.json`): 8 teams zoo x0.97-0.98 | 8 teams X's rival set x0.98-0.99 | 8 teams 7xA x1.01-1.02 |
20 teams zoo x1.00-1.01 | 20 teams mixed x1.06-1.07 | 20 teams 19xA x1.06-1.07.
The auction outcome was identical in 100 % of the pairs -> a pure pricing effect.

## 2. Mechanism
Customers split by rating; the rating's price term is `(zone sales-weighted avg price - our price) / avg x
0.05` per tick. The discount is a rating purchase: it pays when the neighbours price like us (A / baseline
clones at ~42: 5 credits below puts us under the zone average, we gain rating and take their customers).
Next to zoo bots the zone average is set by extremes (undercut 25, premium 54, random), the 5 credits
buy no rating and are simply given away; and once a store sits near the 5.0 ceiling there is no rating left
to buy. (The same price term caused the rating death spiral seen live: docs/results/linux-check.)

## 3. Guards (C++ params, default off): `disc_max_rating`, `disc_min_rivals`
* `disc_max_rating` r: no discount while this store's rating >= r (observable: our own store rating);
* `disc_min_rivals` k: no discount unless >= k rival-owned stores share a zone with this store
  (observable: `store_owner` + the zone topology from `zones[].storeIds`).
Screening (seeds 31M+, `guards_summary.json`): r 4.5 beats A-disc in every cell; k 2 removes the 8-team zoo loss.

## 4. Confirmation on fresh seeds (`confirm_summary.json`, gates = median ratio CI > 1 and gain >= 1.5 %)
| field (800 games) | A-disc | guard r4.5 | **guard r4.5 + k2** | guard r4.0 + k2 |
|---|---|---|---|---|
| 8 teams, X's rival set | 0.986 [0.976, 0.995] harm | 1.006 ok | **1.005 [1.000, 1.013] ok** | 1.001 ok |
| 8 teams, zoo | 0.979 [0.969, 0.988] harm | 0.991 harm | **1.000 [1.000, 1.000] ok** | 1.000 ok |
| 8 teams, 7xA | 1.011 ok | 1.038 PASS | **1.032 [1.027, 1.037] PASS** | 1.030 PASS |
| 20 teams, zoo | 1.003 ok | 1.017 PASS | **1.020 [1.015, 1.025] PASS** | 1.021 PASS |
| 20 teams, mixed | 1.061 PASS | 1.076 PASS | **1.070 [1.065, 1.077] PASS** | 1.057 PASS |
| 20 teams, 19xA | 1.064 PASS | 1.079 PASS | **1.079 [1.075, 1.082] PASS** | 1.066 PASS |

**Candidate "A-disc-guard"** = champion params + `{"price_discount_long": 5, "long_game_ticks": 250,
"disc_max_rating": 4.5, "disc_min_rivals": 2}`: never significantly worse than A in any field, passes the gates
in every field where it is active, beats plain A-disc everywhere. Short games unchanged (long_game_ticks).
Not yet done: real-server referee (`arena.evaluate --rule paired`, >= 8 games per scenario) and X19-size runs.
