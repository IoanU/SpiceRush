---
id: C004
title: Endgame supply sizing (no leftover stock, no 3-for-2 contracts)
status: ready
owner: -
branch: exp/C004
params: {"endgame_sizing": true}
priority: 3
updated: 2026-12-04T10:00Z
---
## Hypothesis
Near the end the baseline still keeps a 10% stock buffer and signs short contracts (d=3 → 2
deliveries for 3 paid). Unsold stock is scored only at the cheapest supplier price; prepaid ticks
past the end keep (1 − penalty) of their value. Dossier §4.6, HANDOFF §7.

## Change (for the engineer)
`BaselineParams.endgame_sizing: bool = False`. When on, in the last `contract_cap()` ticks of the
planned horizon: buffer → 0; sign a contract only if expected margin over its deliveries
(price − offer×d/(d−1)) > 0 and its deliveries ≤ remaining ticks; prefer topping up running
contracts' coverage over new short ones. Unit test on the decision helper.

## Acceptance (for the evaluator)
Default rule; also report final inventory value and contract value (results.json) vs champion.

## Notes

## Log
- 2026-12-04T10:00Z planner: ready — seeded from the dossier
