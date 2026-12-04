---
id: C005
title: Price below the zone average when rating pays back (long games)
status: proposed
owner: -
branch: exp/C005
params: {"rating_lookahead": true}
priority: 4
updated: 2026-12-04T10:00Z
---
## Hypothesis
Below-average prices raise rating (+0.05 × relative gap per tick) → more customers next ticks.
Myopic pricing ignores this; it matters when the remaining horizon is long (Power TAC TacTex
lookahead [PTAC-13]). Dossier §4.3, §5.2.

## Change (for the engineer)
Planner to refine before `ready`: lookahead over candidate prices with `econ.shop_tick`
(needs a rivals' price assumption — zone average unknown to players; infer from ratings, §7.2).

## Acceptance (for the evaluator)
Needs a long-game scenario (≥ 300 ticks) added to scenarios.json by the planner.

## Notes

## Log
- 2026-12-04T10:00Z planner: proposed — needs design
