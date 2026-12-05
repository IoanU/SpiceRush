# Organizer answers (hackathon Discord, 2026-12-04) — what they change for us

Quotes are from SAP organizers; "maybe" answers are marked. Everything here overrides older assumptions
in PLAN.md / priors, but the organizers said "don't rely on it" for tick count and auction duration.

| # | Fact (organizer) | Certainty | Impact on us | Action |
|---|---|---|---|---|
| 1 | Playing tick ≈ **2 s** (as now) | "probably" | ~2000 ms decision budget per tick: speed is not the live bottleneck; C++ matters for simulation volume | none |
| 2 | Final auction strategy: **SEQUENTIAL** | firm | ZONE_PARALLEL logic is untested-in-final; tune/evaluate on SEQUENTIAL first | referee scenarios: SEQUENTIAL weight up |
| 3 | **3 final rounds, 3 different maps** | firm | no map memorization; generalization across generated maps (X4) is the right test bed | held-out generated maps in every evaluation |
| 4 | Players **cannot see rivals' prices** (`publicStoreVisibility=false` for players); only ratings | firm | strategies must not read rival prices. Checked: pricing MPC infers the zone average from our own rating change; no policy peeks | none (verified) |
| 5 | **Exactly 40 outposts**, **max 2 per team** | firm | ≤ 20 teams can own 2 each; with fewer teams stores stay unsold → cheap stores late in the sequence | sim: 39–42-store maps (`generate_map(seed, 13–14)`), `max_stores_per_team = 2` |
| 6 | Playing phase ≈ **500 ticks** | "around, don't rely on it" | max contract duration = 10 % of T ≈ 50; our tick-1 cap probe gives T ± 10 at tick 1. Our prior range (30–200) never sampled 500 | ✅ done: prior now 30–600 incl. 300/400/500/500/600 (X4, 252a04a); since 2026-12-05 N(500, 25) in [450, 550] (PR #6) |
| 7 | Auction round ≈ **10 s**, one outpost at a time, 500 ms between bid attempts | "maybe" | 40 rounds ≈ 7 min of auction; sniper timing matters (≤ 19 attempts per round) | none |

## Experiment: should we raise the game-length guess used for bidding to 500? — No

During the auction the game length is unknown (the cap probe only works in PLAYING), so bids value a
store as `profit/tick × (prior_T − 2) × haircut`. Since every team heard "≈ 500", we tested raising the prior.

C++ engine, final-like settings: 500 ticks, 20 teams, 39-store generated maps, 2 stores/team, SEQUENTIAL,
24 games, half the seats `baseline` with `prior_playing_ticks = 50`, half with `500` (seats alternated):

| prior_playing_ticks | mean score | median | p10 | stores won / team |
|---|---|---|---|---|
| **50 (current)** | **1,704,993** | **1,624,924** | **1,183,513** | **2.00** |
| 500 | 942,603 | 842,626 | 468,140 | 1.10 |

Why: in a 500-tick game a store earns far more than anyone's cash, so the binding constraint is cash,
not store value. Bidding up to the whole balance for the first store leaves no money for the second store
or for stock. Confirms MATEI's 16:32 finding (T is a common multiplier; keep prior + probe).
Caveat: the sim auction is a sealed cap model (winner pays 2nd cap + 1), not the live ascending/sniping auction.

## Competition format (organizers' kick-off deck `docs/slides-competitors.html`, re-read 2026-12-05)
| Fact | Source slide | What we do about it |
|---|---|---|
| Production server URL + our API key arrive **Sunday morning**; bots run on our own laptops | "The Sunday final" | `run-champion.sh` (https auto-tunnel), `COMPETITION_DAY.md` preflight |
| **Three scored rounds**; standings = **sum of each round's net worth** | "Three rounds. One accumulated score." | every round counts equally: no risky all-in bets on one round |
| Each round: LOBBY → AUCTION → PLAYING → FINISHED; read the phase on start/reconnect, not a local timer | "Four match phases" | the bot already resyncs phase on start; supervisor restarts on crash |
| **Between rounds: edit → test → reconnect** (bots autonomous *during* a round) | same slide | X20 between-rounds kit: learn the round's settings from our flight record, re-tune with the fast simulator, humans decide |
| Round score = cash + stock at the cheapest reference cost + refund value of QUEUED/ACTIVE contracts (penalty applied) | "Your score is the wealth still in your house" | engine scores identically (X5 parity) |
| **Top 7** houses pitch: **10 min + 5 min Q&A**, explain the strategy and "reason us through its ranking" | "The final pitches" | deck fits 10 min, strategy-first, a "how we played the three rounds" slide filled from `deck/rounds.json` |
| Final = **0.70 × competition points + 0.30 × pitch points** (top 7 → 100·90·80·70·60·50·40); a pitch can move one place | same slide | the bot is the main event; the pitch can win one place |
