# HANDOFF — Spice Rush bot project

Read this first. It is written so that another engineer/agent can continue without the chat history.
Date of this hand-off: 2026-12-04. All work is on `main` of the private repo (§10), merged from
`setup/research-and-dev-env`; the organizers' original is the `upstream` remote.

> **State on 2026-12-05 (read this before §4–§9, which describe the Python baseline of 2026-12-04 morning).**
> The champion is now **combo A: the C++ live bot `spicebot_cpp` + `auction_a1`** (`workflow/champion.json`,
> `"runtime": "cpp"`, run by `scripts/run-champion.sh`, https through `scripts/tls_tunnel.py`). Rules R1–R3
> (`docs/RULES_UPDATE.md`): SEQUENTIAL only, max 2 stores per team, final day 20 teams × 40 stores, ~500 ticks.
> The referee plays 20 seats on `workflow/maps/final20-s*` against a C++ zoo; the C++ engine (`engine/`) runs
> offline games bit-exact with the server (`bots/sim/replay_parity.py`); the map generator draws its parameters
> from priors around the organizers' `generation.json`; the Simulation Dashboard (README §8b) runs and replays
> local 20-bot games. Progress logs: `team/status/*.md`; the human decisions: `team/ALGO_DECISIONS.md`.

## 1. What this project is

HackITall 2026 "The Spice Rush": ~20 teams each run an **autonomous bot on their own laptop**
against one shared production server (URL + API key given **Sunday morning**). Each round: LOBBY →
AUCTION (bid for outposts = stores) → PLAYING (sign prepaid supplier contracts, set one price per
store, customers buy) → FINISHED. Score per round = net worth. **3 scored rounds, summed**;
combined standings first sort by the *worst classification across rounds* (DNQ/DNS/DSQ rank below
everyone clean). Top 7 then pitch (final = 0.7 × competition rank points + 0.3 × pitch points).

**Authority:** `docs/GAME_MANUAL.md` is the absolute source of truth (user's instruction). Consult it
whenever in doubt. The server code in `game-server/` is "the same code that runs the competition"
and was only used to clarify details.

## 2. Repository map (upstream + what was added)

| Path | Origin | Content |
|---|---|---|
| `docs/GAME_MANUAL.md`, `README.md` | upstream | Rules (authority) and server/API reference. |
| `docs/slides-competitors.html` | upstream | Kick-off deck (31 slides, RO/EN, speaker notes). |
| `game-server/` | upstream | Spring Boot 4 / Java 25 game server (H2 in-memory with `local` profile). |
| `playbot/` | upstream | Reference Go bot (weak; see §6). |
| `player-console/`, `map-renderer/` | upstream | Browser console (served at `/player/index.html`). |
| **`docs/research/GAME_MECHANICS_VERIFIED.md`** | new | Every rule with its source (manual/code/live run), information availability, non-obvious consequences. |
| **`docs/research/SLIDES_ANALYSIS.md`** | new | Slide-by-slide visual + notes analysis; competition-format facts not in the manual. |
| **`docs/research/IDEAS_DOSSIER.md`** | new | Ideas per feature (auction, supply, inventory, pricing, ratings, multi-zone, opponents, cash, engineering, pitch) with similarity to other competitions, priority and status. |
| **`docs/research/SOURCES.md`** | new | Every write-up/paper read (TAC SCM, Power TAC, TAC Travel, eBay sniping, sequential auctions, algorithmic pricing, ANAC, IMC Prosperity, AtCoder, Battlecode 2019–2026, CodinGame, Halite, Lux) + what was taken. |
| **`bots/`** | new | Python bot `spicebot` + local arena (`arena`). See `bots/README.md`. |
| **`scripts/`** | new | `setup-tools.sh` (portable checksum-verified toolchain), `env.sh`/`env.ps1`, `build-server.sh`, `run-server.sh`, `build-playbot.sh`. |
| `.tools/`, `runs/` | new, git-ignored | Toolchain binaries; match artifacts (results, logs, flight records). |

## 3. Environment (Windows 11 + Git Bash verified; Linux x64 supported by the scripts)

The machine had none of the prerequisites; everything is **portable under `.tools/`** (no admin,
no global PATH change), downloaded from official sources with checksum verification:
Temurin JDK 25.0.5.1, Maven 3.9.16, Go 1.27.4, uv 0.13.12 (uv provides Python 3.13).

```bash
git config core.longpaths true      # needed on Windows: some server source paths are long
bash scripts/setup-tools.sh         # idempotent; downloads + verifies into .tools/
source scripts/env.sh               # (PowerShell: . .\scripts\env.ps1)
bash scripts/build-server.sh        # -> game-server/target/retail-sim-0.0.1-SNAPSHOT.jar
bash scripts/build-playbot.sh       # -> playbot/bot.exe (reference bot, arena spec "go")
bash scripts/run-server.sh          # local profile, http://localhost:8080, admin secret changeme-local
cd bots && uv run pytest -q         # 51 tests, incl. every worked example of the manual/slides
uv run python -m arena.match --bots py:baseline "go:--contract-dur 5 --contract-qty 60" py:baseline
```

Notes: the local server is in-memory — **every restart is a clean slate** (seeded teams Alpha…Theta,
keys in README §2 and `bots/arena/admin.py`). Game timing minimums: tick ≥ 500 ms, auction round
≥ 1 s, so a 50-tick game with 24 sequential 2-s rounds takes ~75 s. Windows MAX_PATH: this
checkout currently lives in a very deep folder; `spicebot/paths.longpath()` handles >260-char paths
for the recorder/analyzer. Moving the repo to a short path (e.g. `C:\dev\SpiceRush`) avoids such issues.

## 4. The bot framework (`bots/`)

* `spicebot/econ.py` — **exact** ports of the server formulas (Java half-up rounding, customer
  split, demand pool, willingness, shared-shelf allocation, fulfilment + price rating terms,
  refund with floor penalty, score, contract cap). `shop_tick()` simulates shopping + re-rating for
  a whole map (basis for an offline simulator). Tests reproduce the manual's rating example
  (3.013889 / 2.981778), refunds (1 200, 800/400), net worth (13 000, 95 100), allocation (3/4, 10/20).
* `spicebot/client.py`, `sse.py` — REST + SSE with header auth, integer coercion, 429 handling,
  reconnect/backoff/resync, *uncertain write* handling (never blindly retry a write).
* `spicebot/state.py` — world model; docstring lists where each fact comes from.
* `spicebot/bot.py` — runtime: identify + stream in LOBBY; 50 ms auction poller; detects PLAYING by
  polling `/game/state` once no round is open (acts **before tick 1**); probes the contract-duration
  cap (`durationTicks: 100001` is always rejected before charging → reveals cap ⇒ playingTicks);
  runs `on_tick` once per tick after that tick's `contracts` event; exits on FINISHED.
* `spicebot/strategy/baseline.py` — parameterized baseline (`BaselineParams`), summarized in its
  docstring: value-capped sniping + must-win guard; exact-demand price optimizer with stock
  rationing; contract pipeline with the cancel trick and stuck-queue rescue; endgame dump.
* `spicebot/recorder.py` — JSONL flight record of every event and write+response
  (`runs/<run>/<Team>/bot-*.jsonl`); `arena/analyze.py` prints it tick by tick.
* `arena/match.py` — creates + publishes a game via the admin API, launches bots as subprocesses
  (specs: `py:<strategy>[:<json params>]`, `go[:<flags>]`, `none`), waits until all are identified
  and connected, starts the auction, waits for FINISHED, saves `results.json`/`summary.json`.
* `arena/tournament.py` — N matches with seat rotation; mean/median/min score, rank, stores,
  zero-store games per spec.

* `spicebot/estimate.py` — online learners for hidden settings (§5b); `arena/latency.py` — request
  latency benchmark (Python vs curl), run it against the production URL on competition morning.

Run a bot against any server: `uv run python -m spicebot --server URL --api-key KEY --log-dir ../runs/live`
(add `--playing-ticks N` only if the organizers announce it).

## 5. Verified facts that matter most (details: `docs/research/GAME_MECHANICS_VERIFIED.md`)

1. **Never DNQ**: own ≥ 1 store in every round (worst classification across rounds dominates).
2. A contract signed after tick t activates at t+1 and delivers t+2 … t+duration (max d−1
   deliveries); verified live. Default cap = 10% of playingTicks (5 for 50 ticks).
3. **Cancel trick** (manual's refund formula): cancelling an ACTIVE contract at `endTick−1` refunds
   80% of 2 ticks for 1 forgone delivery → unit cost 1.133× list instead of 1.25× (d=5). Verified
   live to the credit (+3 514 per contract in the first run). Behind `use_cancel_trick` (default on).
4. Customers split by rating among *owned* stores regardless of stock/price; next tick's split is
   exactly computable from `zone-stats` → demand is nearly deterministic.
5. Pricing ≥ R (= k × avg listed supplier price) ⇒ willing demand 0 ⇒ no stockout penalty.
6. Store→zone membership is not in REST for the Default map (auction events + `zone-stats` give
   it); uploaded maps with geometry expose it in `GET /game/map` before the auction.
7. No `tick` events during AUCTION: read balance with `GET /teams/me` (LOBBY balance is 0).
8. `POST /contracts` returns no id; ids arrive via the `contracts` SSE event.
9. playingTicks, tick interval, demand/rating/contract settings are **not readable by players**
   and may never be announced → **the bot learns them online** (see §5b). Only pass
   `--playing-ticks` / `--econ` if the organizers do announce values.

## 5b. Adapting to unknown game settings (user requirement: "must adapt to any parameters")

`spicebot/estimate.py` + `BaselineStrategy.learn_from_tick` (tests: `bots/tests/test_estimate.py`):

| Setting | Learned from | Live result (bots told nothing) |
|---|---|---|
| demandPerCustomer, k | regression of own sales (stock before − after) on customers × price, refined on the exact rounded model; every observation cross-checked with Δ totalRevenue; ±6% price exploration on the first 6 stocked ticks; 10% stock buffer keeps observations un-censored; zero sales with stock ⇒ k ≤ p/w ⇒ price drops | `hidden1` (dpc 2.2, k 2.4): 2.19 / 2.40 by tick 5 · `hidden2` (1.2 / 3.5): 1.19 / 3.52 |
| cancel penalty | exact solve of score − cash − shelf·min price = Σ refund(π); cancel trick auto-off when 2(1−π) ≤ d/(d−1) | 50% → trick off; 10% → trick on (both at tick 2) |
| playingTicks | contract-cap probe → T ∈ [N/f, (N+1)/f); plan at the lower bound (organizers use round numbers), then the 80% quantile of what remains if the game goes on; geometric fallback if f was wrong | cap 7 → planned 70 (real 70); cap 6 → 60 (real 60) |
| contract cap, auction settings, map, initial rating | probe / API | exact |

Still on priors: everything *during the auction* (store valuation uses dpc/k/T priors —
`--prior-playing-ticks`, default 50), rating scales and fulfilment target (not used by the baseline).
Arena default is now competition-like: py bots get **no** settings (`--tell-bots` to pass `--playing-ticks`).

## 5c. Latency (question raised: "C++ because latency matters?")

Where time matters: **only the last-second auction bid** (hard close). Contract priority is by
offered price, not time; prices are read at tick time; tick decisions have ≥ 500 ms.
Measured on localhost (`uv run python -m arena.latency`, plus `scratchpad` variants):
curl (C) p50 0.5–1.1 ms · Python httpx **sync** 1.0 ms · Python httpx **async** 4.6 ms ·
any client using the name `localhost`: 0.26–2 s spikes on new connections (server listens on
IPv4 only). Fixed: defaults now use `127.0.0.1`. In production the laptop→server network RTT
(likely 5–50 ms with jitter) dominates the 1 ms language difference.
**Decision (user): stay in Python, fix the sniper.** Implemented in `spicebot/sniper.py`
(tests: `bots/tests/test_sniper.py`):
* dedicated thread + warm **sync** connection (≈ curl latency); `time.sleep` precision < 1 ms;
* the strategy only sets caps/priorities (`BaselineStrategy.feed_sniper`); the thread fires a
  pre-final bid (`deadline − margin − (cooldown + gap)`) and the final word (`deadline − margin`),
  `margin = clamp(2·p90 RTT + 25, 30, 400)` ms; ZONE_PARALLEL batches spread earlier slots to
  lower-priority rounds; never more leading rounds than free store slots, never more committed
  than spendable cash;
* cooldown counted from **response receipt** (the server stamps it on arrival) — removed the 429s;
* clock offset (server − local) from always-valid bounds: round openings (receipt time taken in
  the SSE reader), accepted/expired bids, and the HTTP `Date` header of every response probed by
  **binary search** (each probe aimed at a presumed second boundary halves the interval; < 20 ms in
  ~14 probes). Estimate = the upper bound unless a tight bound exists ⇒ never late. Live lesson:
  the first round's OPEN event can arrive ~1 s after the round started (server busy at auction
  start) — a heuristic budget there underestimated the offset by ~600 ms;
* `BID_TOO_LOW` responses reveal the true high bid (parsed) — staler SSE data is ignored.
Arena now waits `--settle-s` (6 s) after all bots connect before starting the auction (like a lobby).
Final live validation (`runs/*-snipe-w-*`, 4 identical baselines, 2× SEQUENTIAL + 1× ZONE_PARALLEL,
3-s rounds): offset estimate ≥ 0 in every bid (min +0.2 ms, truth 0) ⇒ no late bid; 0 ROUND_EXPIRED /
NO_OPEN_ROUND / 429; final word typically 50–75 ms before the deadline. Cost of safety: before the
Date sync converges (first round only) a bid can go up to ~1 s early.

## 6. Results so far (local, Default map, 50 ticks @ 500 ms)

| Run | Outcome |
|---|---|
| `runs/*-first`: baseline vs 3 reference bots | baseline 347 717 (2 stores for 3 credits); reference bots ~100 000. Verified contract timing, refunds, score composition, endgame (final score = cash). |
| `runs/*-zp8`: 3 baseline variants + 5 reference bots, ZONE_PARALLEL | baselines 258k / 193k / 187k, no errors; reference bots won ≤ 1 store. |
| `runs/*-trickab*`: tournament, 4 games × 4 seats, rotated | cancel trick ON: mean 337 907, median 294 990, min 254 076 · OFF: mean 270 625, median 266 625, min 188 439 (n = 8 each; store luck dominates variance — consistent with the theory, not yet statistically strong). |

**Reference Go bot caveats:** with defaults it reads balance from tick events (0 during AUCTION) so it
bids `max(0.3×0, high+1)`; it stops bidding after its first bid even if outbid; `--contract-dur 20`
exceeds the 5-tick cap so all its contracts are rejected. Use `go:--contract-dur 5 --contract-qty 60`
and do **not** treat beating it as evidence of strength — build a sparring zoo (dossier §9.4).

## 7. Known limitations of the baseline (start here)

* Auction valuation is heuristic (owned-stores-per-zone estimate, haircut 0.5, `n_teams` from the
  LOBBY list = all registered teams, not the roster). No portfolio/marginal value (two stores in
  one zone split the same customers — happened in the first run). No use of `GET /game/map` topology
  for pre-planning yet (state loads it; strategy doesn't plan with it).
* Posts the normal price before the first delivery (should post ≥ R to avoid the early stockout
  penalty — dossier §4.2).
* Myopic pricing; ignores the rating-investment value (matters for long games).
* Endgame: a last 3-tick contract delivers 2 units per 3 paid; inventory sometimes left over at the
  end (468 units in `zp8`), valued only at the cheapest supplier price.
* ZONE_PARALLEL handling is basic (one bid per poll by surplus, no close-order reasoning).
* No rival modelling. Online estimation covers dpc, k, penalty and game length (§5b), but auction
  valuation still runs on priors (nothing is observable before PLAYING).
* Supply fragments into many small contracts (min order 5 units) — harmless but noisy.
* Identical baselines collide in the same snipe slot (many `BID_TOO_LOW`); fine vs other teams,
  but randomizing the slot by a few ms is an easy improvement.

## 8. Recommended next steps (priority order, as of 2026-12-04 morning — status added 2026-12-05)

1. **P0** Sunday morning: run `arena.latency` against the production URL; check the `snipe` notes
   of the first round (offset, to_deadline_ms) and adjust `snipe_*` params if RTT is high.
   Settings may stay unknown: keep the learners (§5b) robust; if the organizers do announce values,
   pass them as CLI overrides.
2. **P0** Auction robustness: must-win guarantee incl. fallback cases, roster-based `n_teams`,
   topology-based planning when `/game/map` provides it. *Done in the C++ champion (`auction_a1`, must-win params).*
3. **P1** Pre-delivery price ≥ R; endgame optimization (contract sizing in the last ~d ticks).
   *Done: C001 `hold_price_until_stock` (ACCEPT +4.90%), `s2_frontload` in the champion params.*
4. **P1** Sparring zoo + map zoo (map ZIP generator → `/admin/map/upload`, format in README "Maps").
   *Done: C++ zoo (`engine/policies/zoo.cpp`), `arena.maps`, generator with priors.*
5. **P1** Offline simulator on `econ.shop_tick` + contracts/auction; validate parity against flight
   records; parameter sweeps choosing flat robust regions. *Done: C++ engine + batch runner, real-server
   replay parity 392/392 team-ticks (X5), sweeps in `bots/learn/`.*
6. **P2** Rating-investment pricing (lookahead), supplier/rival models, ZONE_PARALLEL close-order logic.
   *Open: rating investment (card C005); ZONE_PARALLEL is moot under R1.*
7. Competition day: freeze a tested commit; `pytest` + one local full match before each reconnect;
   measure RTT/clock skew to the production server and set `snipe_lead_ms`; keep the stream alive;
   keep flight records of every round for between-round analysis and the pitch.
   The improvement work itself now runs through the 3-agent loop (§9): items 2–6 are its backlog.

## 9. The 3-agent loop (planner / engineer / evaluator, one machine each)

Protocol: `workflow/README.md`. Agents on different machines communicate **only through commits**
on `origin`: experiment cards (`workflow/cards/`, state machine enforced by `bots/arena/board.py`),
branches `exp/<ID>`, reports (`workflow/reports/`) and `workflow/champion.json` (= `origin/main` +
accepted params; competition runs it with `scripts/run-champion.sh`).
* **Planner** keeps ≥ 2 cards `ready`, turns reports into `workflow/LEARNINGS.md`, resets stale claims.
* **Engineer** builds one card behind params (defaults = champion), tests + smoke match, pushes `exp/<ID>`.
* **Evaluator** runs `arena.evaluate` (candidate vs champion on `workflow/scenarios.json`, 20 seats on the
  40-store maps since R3, seats rotated, bots told nothing), applies the fixed rule, merges accepted branches.
New machine: `git clone … && bash scripts/agent-setup.sh <role>` → then in a Claude Code session in
that clone: `/loop Follow workflow/prompts/<role>.md for one iteration.`
Dry run done on one host with two extra clones (SR-engineer, SR-evaluator): claim → build → push →
evaluate → merge → learnings, all through commits. **First result: C001 ACCEPT (+4.90%)**, now in the
champion (`hold_price_until_stock`); report `workflow/reports/C001-*.md`.
Lessons fixed on the way: worktrees
of a deep Windows folder cannot push (`'$GIT_DIR' too big`) → one clone per agent; a `C:/…` path
from git broke `PATH` in Git Bash → `cygpath`; card times are UTC (`role@machine` owners).

## 10. Housekeeping

* Remotes: `origin` = **private** team repo https://github.com/IoanU/SpiceRush (`main` = organizers'
  code + all of this work; `setup/research-and-dev-env` = the same history, kept for reference);
  `upstream` = organizers' repo https://github.com/lmarsanu/SpiceRush.git (`git fetch upstream`
  then merge to pick up rule/server changes).

* The local server started during this session runs from `runs/server/` (`java -jar … --spring.profiles.active=local`); stop it with Ctrl+C / by ending the process.
* Research scratch (downloaded PDFs → text) was kept outside the repo; everything needed is in `docs/research/`.
* Upstream `.gitignore` was extended for `.tools/`, `runs/`, Python caches, `playbot/bot.exe`.
