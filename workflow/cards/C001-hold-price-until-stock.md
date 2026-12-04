---
id: C001
title: Post an unsellable price until stock exists
status: closed
owner: planner@DESKTOP-CVQ4G9C
branch: exp/C001
params: {"hold_price_until_stock": true}
priority: 1
updated: 2026-12-04T10:41Z
---
## Hypothesis
The fulfilment penalty is measured against *willing* demand (GAME_MANUAL "How Ratings Work").
Before the first delivery (never earlier than tick 2) and during any tick where the store will have
no stock, a normal price creates willing demand with 0 sold → −0.04 rating per tick (default scales).
Posting a price ≥ R makes willing demand 0 → no penalty, no price-term effect (only actual sales set
the zone average) and no lost revenue (nothing to sell anyway). Slide 11 shows rivals at 2.5–2.6 by
tick 17, so early rating is cheap to protect. Dossier §4.2.

## Change (for the engineer)
`BaselineParams.hold_price_until_stock: bool = False`. In `BaselineStrategy.on_tick`, when
`stock_next == 0` and the param is on, set the price to 1_000_000 (API max) instead of
`ideal_price`; also in `price_owned_stores_early` (prices set during AUCTION) and `initial_price`
use 1_000_000 when on. The normal path resumes automatically the tick stock is expected
(`stock_next > 0`). Make sure the exploration (`explore`) and the learning observations skip ticks
priced at 1_000_000 (they carry no demand information). Unit test: with the param on and no stock,
the chosen price is 1_000_000; with stock, unchanged.

## Acceptance (for the evaluator)
Default rule. Also check in one flight record that ratings at tick 2–3 are ≥ the champion's.

## Notes
Built on exp/C001: `BaselineParams.hold_price_until_stock` + `BaselineStrategy.empty_shelf_price` (HOLD_PRICE = 1_000_000), used in on_tick (no stock) and price_owned_stores_early. Tests: bots/tests/test_c001_hold_price.py. Smoke on 8082: 0 errors, 2 stores, holds then normal prices.

## Log
- 2026-12-04T10:00Z planner: ready — seeded from the dossier
- 2026-12-04T10:20Z engineer@DESKTOP-CVQ4G9C: building — claimed
- 2026-12-04T10:22Z engineer@DESKTOP-CVQ4G9C: built — branch exp/C001 pushed, tests + smoke green
- 2026-12-04T10:23Z evaluator@DESKTOP-CVQ4G9C: evaluating — claimed
- 2026-12-04T10:40Z evaluator@DESKTOP-CVQ4G9C: accepted — ACCEPT +4.90% (3/3 scenarios up, 0 errors, 0 zero-store); merged
- 2026-12-04T10:41Z planner@DESKTOP-CVQ4G9C: closed — learnings recorded; dossier §4.2 updated
