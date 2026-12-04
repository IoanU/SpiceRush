---
id: C006
title: Validate the C++ live bot against the Python champion
status: rejected
owner: IOAN_REGELE
branch: ioan/live-bot-validation
params: {}
priority: 5
updated: 2026-12-04T12:23Z
---
## Hypothesis
The C++ runtime can play a complete match on the Java server. The registered fixed policy buys at most one store and places no supply orders. Its score measures the starting point for future C++ policies.

## Change
Add the cpp:<policy>[:<json>] seat format to arena.match. Use the existing evaluator and the champion settings in workflow/champion.json.

## Acceptance
Verify the C++ flight record reaches FINISHED in a smoke match. Use arena.evaluate across the three standard scenarios for the competitive decision.

## Log
- 2026-12-04T12:05Z IOAN_REGELE: ready
- 2026-12-04T12:05Z IOAN_REGELE: building
- 2026-12-04T12:06Z IOAN_REGELE: built
- 2026-12-04T12:06Z IOAN_REGELE: evaluating
- 2026-12-04T12:23Z IOAN_REGELE: rejected — REJECT cpp:fixed, -70.49% across 12 Java games; all 48 C++ seats finished. See workflow/reports/C006-20261204-142321.md.
