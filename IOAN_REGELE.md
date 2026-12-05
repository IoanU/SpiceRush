# IOAN_REGELE handoff (2026-12-05)

**Champion:** combo A — the C++ live bot `spicebot_cpp` with `auction_a1` and the params in
`workflow/champion.json` (`"runtime": "cpp"`), chosen by the humans (`team/ALGO_DECISIONS.md` §6). The later
referee runs A+2 vs A and A+discount vs A were both REJECT (`workflow/reports/Aplus2-*`, `Adisc-*`), so it stands.

**Rules** (`docs/RULES_UPDATE.md`): SEQUENTIAL auction only, at most 2 stores per team, final day 20 teams × 40
stores, playing phase around 500 ticks. Every referee game has 20 seats on `workflow/maps/final20-s1..s4`.

What I added after C006 (details and verdicts: [status log](team/status/IOAN_REGELE.md), [tasks](team/IOAN_REGELE_TASKS_1.md)):

* **Referee for the final shape** (PR #2, #3): rules R1–R3 in the scenarios and the sim prior, 40-store maps,
  local teams 9–20 created on demand, field = 2 × each of the 6 C++ zoo bots + 2 elite + 2 research + 2 + 2.
* **Simulation Dashboard** (PR #4, #5, #7; README §8b): one-click games with any mix of our bots, real
  pause / step / speed up to 40× (also for the auction), every bid of every round, a per-tick log, standings,
  charts and a timeline to rewind what the page recorded.
* **Map generator and settings priors** (PR #6): every generator parameter is drawn per map from a normal
  prior centred on the organizers' `generation.json` (1–4 zones per store, supplier capacity proportional to
  price); the playing phase is drawn from 450–550 ticks.
* **C++ crashes seen in the dashboard** (closed): they came from an `engine/build` binary older than X's fix
  `7afbe49`. With a fresh build: 0 crashes in 3 × 20-bot games and a 400-tick game at 40×. The dashboard now
  flags a C++ binary older than its sources ("⚠ old build").

**Open:** I3 deck + pitch numbers, I4 AWS for big batches. Worth asking the organizers: whether the final maps use
the same `generation.json` (20 players × 2 stores) and what `shelfCapacityRemainingDemandPercent`,
`startingDemandVariationLimitPercent` and `allowCompleteZoneCapacity` do — our generator still guesses those.
