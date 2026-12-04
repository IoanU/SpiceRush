# Competitor deck (`docs/slides-competitors.html`) — slide-by-slide analysis

How it was analysed: the deck was rendered in a browser (1440×860, EN and RO) and **every slide
was inspected visually** (screenshot), plus its text and the speaker notes embedded in
`<template data-notes>` (RO + EN). The only raster image inside the deck (slide 11, a real local
match in the Player Console) was extracted at full resolution and inspected.
The manual stays the authority; the deck adds **competition-format facts** not in the manual
(marked ★).

| # | Title (EN) | What the visual shows | What matters for us |
|---|---|---|---|
| 1 | Build a house that trades for itself | Desert outposts, drill, tents; "~20 houses · autonomous bots · three final rounds" | ★ ~20 teams; ★ **three final rounds**; notes: standings **sum net worth across the three rounds**. |
| 2 | Contents | 5 chapters | — |
| 3 | 01 Raise Your House (divider) | — | — |
| 4 | An unforgiving desert planet | Crystal (spice) graphic | Story only; notes: **no weather/combat mechanics**. |
| 5 | You receive a complete practice environment | Server / reference bot / manual+console | Same rules locally as in competition; competition = organizer-provided URL + key. |
| 6 | You build your house's autonomous bot | Laptop ⇄ server: observe (phase, stock, trade) / act (bids, contracts, prices); "Refresh state after reconnecting" | ★ **No human intervention during a round.** Notes: reconcile contracts after reconnect; *"an uncertain write may already have succeeded"*; handle 401/409/429 + Retry-After. |
| 7 | 02 Face the Sands (divider) | — | — |
| 8 | The map defines demand and supply | Two overlapping tribe circles (120, 80) with one outpost in the intersection | Multi-zone outposts share one stock; **drawn distances mean nothing** (no transport cost); drills are global, not tied to tribes. |
| 9 | Your bot must adapt to the map it receives | Practice (2 zones) → competition (3 zones), "Same rules" | ★ **Competition map is unknown in advance** and may differ in zones, populations, outpost counts, capacities, drills. Never hardcode. |
| 10 | The server moves the world through four phases | LOBBY → AUCTION → PLAYING (automatic) → FINISHED | Read phase on start/reconnect, don't rely on local timers. |
| 11 | Run one local match from start to finish | Screenshot of the Player Console mid-match (tick 17, 4 houses, net worths $101k–$115k, 8 drills, a non-Default map: "Glasswind Post", "Dustveil Tribes pop 180") | The organizers already have **another map** (8 drills, different names) → strong hint the competition map ≠ Default. Ratings in the shot 2.5/2.6 (dropped from 3.0 → stockouts early). Price 29 shown. |
| 12 | 03 Master the Spice (divider) | — | — |
| 13 | Turn spice into the wealth of your house | Drills → outpost → tribes; prepayment and sales income arrows | Whole loop must work: owned outpost + active supply + stock + price. |
| 14 | Your score is the wealth still in your house | Cash + stock at cost + refund value = NET WORTH | Outpost price is an expense (no asset value). |
| 15 | Every commitment uses the same budget | Bar: 5 000 outpost / 15 000 contracts / 80 000 cash | Illustrative only; "keep room to react". |
| 16 | You pay before the spice arrives | 10×10×10 = 1 000; SIGN → QUEUED (0 delivered) → ACTIVE (10/tick) → ENDS (read endTick) | Waiting in queue eats the delivery window (endTick fixed at signing). |
| 17 | Everyone competes for the same drill | Capacity 100, 60 committed; offers 14×30 activates, 13×20 waits, 12×10 activates | Highest offer first, must fit entirely; a smaller lower offer can slip in. |
| 18 | Paid spice can disappear before a sale | Storage 100, stock 90, incoming 40 → 30 lost | Match delivery rate to free storage *and* to demand at your price. |
| 19 | Reputation earns your share of the tribe | 4★ vs 2★ → 60 : 30 of 90 buyers | Rating is relative within the tribe; more owners in a zone dilute it. |
| 20 | Move the price. Watch the basin react | Interactive slider: willing demand line, revenue parabola (example cost 10, cap 40) | Revenue and margin peak at different prices; no universal optimum. |
| 21 | Today's service shapes tomorrow's trade | Loop: tribe share → demand fulfilled + relative price → reputation → next tick | Two rating signals; unsold listings don't set the average. |
| 22 | Every advantage has a cost | 5 balance beams: territory vs cash; commit supply vs flexibility; priority vs margin; profit now vs future demand; stock reserves vs excess | Exactly the 5 decision axes of the dossier. |
| 23 | 04 Enter the War (divider) | — | — |
| 24 | Your laptop joins one shared arena | 4 laptops → one production server, "Sunday morning" | ★ Production URL given **Sunday morning**; bot runs **on our laptop** → keep it powered, connected, stream alive. |
| 25 | Three rounds. One accumulated score | Vermillion 112k+118k+130k = 360k vs Ashfall 120k+110k+125k = 355k | ★ Illustrative per-round net worth ~110–130k from 100k; **consistency across rounds wins**. ★ Code may be changed and re-tested **between rounds**. |
| 26 | The top 7 houses take the stage | Competition rank ×0.70 + pitch rank ×0.30; ladder 100…40 | ★ Pitch: 10 min + 5 min Q&A; rubric = strategy & reasoning, technical depth, results interpretation, Q&A. One competition place = 7 pts, one pitch place = 3 pts. |
| 27 | Finish a match. Then improve one decision | Friday: one local match; Weekend: measure one idea; Sunday: production, 3 rounds | Process: change one thing at a time, measure supply, sales, reputation, net worth; **log actions and server responses**. |
| 28 | 05 Weigh Your Fortune (divider) | — | — |
| 29 | How one inventory serves two tribes | Demand 20 + 40, stock 30 → 10 + 20 sold | Proportional split (verified in tests). |
| 30 | Cancellation recovers only the refundable part | Prepaid 1 000: queued → 800 refundable; after 5 active ticks → 500 elapsed, 400 refund, 100 penalty | Refund clock = duration − elapsed ACTIVE ticks, *distinct from endTick* (the basis of the "cancel trick"). |
| 31 | Calculating net worth | 100 000 → 95 000 → 94 000 → 94 600; 94 600 + 100 + 400 = 95 100 | Verified in tests. |

## Takeaways that change how we build

1. **Never DNQ** (worst classification across rounds dominates the combined standings) → the
   auction logic must guarantee ≥ 1 store per round.
2. **Map-agnostic bot**: discover everything at runtime; expect a different map (slide 11 shows one).
3. **Unattended operation**: reconnect, reconcile, survive 429/409, and never crash (slide 6, 24).
4. **Between-round iteration** is allowed → have the analysis tooling (flight records, results)
   ready to diagnose a round in minutes and redeploy safely (no untested last-minute changes —
   Battlecode lesson).
5. **Pitch is 30%** for the top 7 → keep a record of design rationale, experiments and results
   (this repo's docs + `runs/` summaries are the raw material).
