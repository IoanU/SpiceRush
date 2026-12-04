---
id: C003
title: Value the second store marginally (avoid buying into our own zone)
status: ready
owner: -
branch: exp/C003
params: {"marginal_store_value": true}
priority: 2
updated: 2026-12-04T10:00Z
---
## Hypothesis
Two own stores in the same zone split that zone's customers between themselves (first local run:
both stores in Sandsong Ridge). The value of an extra store = customers it takes from *rivals* +
customers of zones we don't serve yet, not its standalone share. Dossier §1.4.

## Change (for the engineer)
`BaselineParams.marginal_store_value: bool = False`. In `store_value`, when on and we already own
stores, for each zone of the candidate store that we already serve, count only the rival share it
captures: pop × (1/(owned_est+1)) × (rival stores / owned_est) instead of pop/owned_est (document
the formula), using known zone membership (auction `zoneNames`, `/game/map`). Unit test: a store in
a zone we already serve is valued below the same store in a fresh zone.

## Acceptance (for the evaluator)
Default rule.

## Notes

## Log
- 2026-12-04T10:00Z planner: ready — seeded from the dossier
