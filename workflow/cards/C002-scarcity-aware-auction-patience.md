---
id: C002
title: Scarcity-aware patience in the auction
status: ready
owner: -
branch: exp/C002
params: {"scarcity_patience": true}
priority: 2
updated: 2026-12-04T10:00Z
---
## Hypothesis
With ρ = teams × storeCap / stores < 1 there are more stores than slots: late rounds are nearly
uncontested (stores went for 1–2 credits locally) and sequential-auction prices tend to decline
(SOURCES [AFTERNOON]). Paying up early is wasted net worth (auction spend is sunk). Dossier §1.3.

## Change (for the engineer)
`BaselineParams.scarcity_patience: bool = False`, `patience_factor: float = 0.35`.
Compute ρ from `state.n_teams` (leaderboard/roster), `auctionSettings.maxStoresPerTeam`, and
`len(state.stores)`. When on and ρ < 0.9 and more than `2 × must_win_rounds_left` rounds remain,
multiply `bid_cap` by `patience_factor` (the must-win escalation keeps working unchanged).
Unit test for the cap function with ρ above/below the threshold.

## Acceptance (for the evaluator)
Default rule; zero-store games must not increase (DNQ risk).

## Notes

## Log
- 2026-12-04T10:00Z planner: ready — seeded from the dossier
