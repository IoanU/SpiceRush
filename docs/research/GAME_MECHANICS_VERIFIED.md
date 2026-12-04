# Game mechanics — verified against the manual, the server code and live runs

**Precedence (decided by the user):** `docs/GAME_MANUAL.md` is the absolute source of truth.
The server code (`game-server/`, "the same code that runs the competition") and live local
runs are used only to *clarify* details the manual leaves implicit. Nothing below contradicts
the manual; where a point is a consequence or clarification rather than a quote, it says so.

Legend: **[M]** stated in the manual/README · **[C]** read in server code (file named) ·
**[R]** observed in a live local run (`runs/`, flight records) · **[T]** covered by
`bots/tests/test_econ.py` (all manual/slide worked examples reproduce exactly).

---

## 1. Information: what a bot can know, and when

| Fact | Where | Notes |
|---|---|---|
| phase, tick, `auctionSettings` (startingBalance, roundDurationSeconds, pollIntervalMs, bidCooldownMs, maxStoresPerTeam, minBid, maxBid) | `GET /game/state` [M][C] | `tick` is 0 through LOBBY/AUCTION. |
| stores: id, name, rating, owner | `GET /game/state` [C] | **No shelfCapacity here** → `GET /stores/{id}` [C `GameController`]. |
| zones: id, name, population | `GET /game/state` [C] | **No store membership here.** |
| store → zones membership | `GET /game/map` → `data.stores[].zones` **only for uploaded maps with geometry** [C `MapUploadService.getRendererData`]; Default map returns `data: null` [R] | Otherwise: `auction` events carry `zoneNames` + `shelfCapacity` of the store on sale (match by **storeName**; no storeId in the event) [C `AuctionEvent`]; `zone-stats` (every PLAYING tick) carries full membership + every store's rating + owner [C]. |
| playingTicks, tickInterval, demand/rating/contract settings | **not exposed to players** [M "obtain other game settings from the organizers"] | `playingTicks` can be inferred: a contract with `durationTicks: 100001` is always rejected *before any charge* with `"Contract duration must not exceed the limit of N ticks"` → N = max(1, min(T, floor(T·fraction))) [C `ContractService`][R]. |
| suppliers: price, capacityPerTick, usedCapacity (ACTIVE only) | `GET /suppliers` [M] | `queuedQuantity` only if organizers enable `exposeQueuedDemand` [M]. |
| my contracts | **only** the `contracts` SSE event [M] | `POST /contracts` returns an **empty 200 — no contract id** [C `ContractController`]. Ids appear in the next `contracts` event (sent every tick and after a cancel). |
| my stores' inventory + rating | `market` event each tick [M] | `usedShelfSpace` is *after* that tick's shopping. |
| every team's score, cash, total revenue | `tick` event leaderboard [M] | Lets you derive rivals' revenue per tick (Δ totalRevenue). |
| rivals' prices / inventory | hidden by default (`publicStoreVisibility=false`) [M] | Verified locally: a team key sees `pricing`/`financials` only for its own stores; the **Spectator** key sees all prices and revenue (`spectatorPriceVisibility`, default true) [C][R]. Use Spectator only for local analysis — competition teams get their own key only. Rival prices must be *inferred* (Δ totalRevenue in `tick`, ratings in `zone-stats`). |
| balance during AUCTION | `GET /teams/me` only — **no `tick` events during AUCTION** [C] | Starting balance is assigned at auction start; it is 0 in LOBBY [M][R]. (The reference Go bot reads balance from tick events → bids "30% of 0" = 1. That is why it wins almost nothing.) |

## 2. Auction (`AuctionService`)

* Each store is auctioned once; order is not predictable from the map [M]. SEQUENTIAL: one round
  at a time; ZONE_PARALLEL: batches open together and close **in descending order of high bid**
  (ties: earlier leading bid first) [M][C].
* A bid must be an integer in [minBid, maxBid], **strictly greater** than the current high bid,
  affordable *at bid time*, before the deadline; the current leader cannot raise; bids cannot be
  withdrawn [M][C].
* **Hard close:** deadlines never extend [M]. The server polls every 250 ms to close rounds [C] —
  acceptance must land before `endsAtEpochMs` (server clock).
* Cooldown 500 ms between **admitted attempts, including rejected ones** → 429 `BID_RATE_LIMITED`
  with `retryAfterMs` [M]. The 429 itself is not an executed bid.
* At close: bids are tried from highest; skipped if the team is at the store cap / not
  participating / cannot pay **at close time**; the first payable eligible bid wins and pays **its
  own bid** (first-price) [M][C]. No re-auction; unbid stores stay unowned forever [M].
* `currentLeader` in a CLOSED event is the highest bidder, **not necessarily the winner**
  (`winOutcome`: HIGH_BIDDER / FALLBACK / NO_BIDS / NO_WINNER) → confirm owners with
  `GET /game/state` [M].
* Bids do not reserve cash or store slots across open rounds [M].
* Stores per team are capped (default 2) [M]. With many stores per team on the map (the map
  generator uses ~3 stores/player [`config/generation.json`]) **supply of stores > total team
  capacity**, so late rounds are typically uncontested — in our local runs stores went for 1–2
  credits [R].

## 3. Contracts (`ContractService`, `SimulationEngine`, `ContractRefundCalculator`)

* Full cost `offeredPrice × qty × duration` is charged at submission [M]. Validation (400, no
  charge): integers, offeredPrice ≥ listed, qty ≤ supplier total capacity, duration ≤ cap [M][C].
* `submittedTick = currentTick` (the last completed tick), `endTick = submittedTick + duration` [M][C].
* Tick order [M]: 1 increment → 2 deliver (contracts ACTIVE at tick start) → 3 expire overdue
  QUEUED, then activate queued (per supplier, highest offeredPrice first, must fit entirely) →
  4 expire ACTIVE at endTick → 5 shop → 6 re-rate → 7 score/finish → 8 broadcast.
* **Consequence [M example][R]:** a contract signed between tick t and t+1 activates at t+1 at the
  earliest and delivers on t+2 … t+duration: **at most duration−1 deliveries**. Verified live:
  signed after tick 1 → `[start 2, end 6]` → cash −21 960 at tick 2 (2×122×18×5), first revenue
  at tick 3.
* `durationTicks: 1` never delivers [M]. Default cap: 10% of playingTicks (5 in a 50-tick game) [M].
* Activation runs **before** ACTIVE expiry → capacity freed by an expiring contract is usable only
  next tick [M]. A renewal at the same supplier needs spare capacity on top of your old contract.
* Deliveries are capped by free shelf space; overflow is lost and not refunded [M].
* Cancel refund = score value (score-neutral at that instant) [M]:
  `remaining = duration` (QUEUED, before endTick) | `0` (unstarted at/after endTick) |
  `max(0, duration − (now − startTick))` (ACTIVE); `refund = remaining·price·qty − floor(20%)` [M][T].
* **Consequence ("cancel trick", documented formula):** the refund clock counts `duration` ticks
  from `startTick`, but deliveries stop at `endTick = submittedTick + duration ≤ startTick +
  duration − 1`. Cancelling an ACTIVE contract right after its second-to-last delivery
  (at tick `endTick − 1`) refunds **80% of two ticks** while forgoing **one** delivery.
  Paid per delivered unit (immediate activation): no cancel `d/(d−1)` (1.25 at d=5) vs cancel
  `0.8 + 0.2·d/(d−2)` (1.133 at d=5) [T]. Verified live: cancel at tick 5 of `[2-6]` 122×18 →
  +3 514 each (= 4 392 − 878) [R]. Gain shrinks with long contracts (1.0056 vs 1.0011 at d=180).
  It is the manual's own formula; still, keep it behind a flag (`use_cancel_trick`) in case the
  organizers object.
* QUEUED contracts that cannot activate expire at endTick with **no refund** → cancel stuck ones
  (80% back) before endTick [M].
* Limits: 256 live / 5 000 total contracts per team → 429 `CONTRACT_LIMIT` [M].

## 4. Shopping, demand, ratings (`SimulationEngine.simulateShopping/updateRatings`) — all [M][C][T]

* Customers split across **owned, participating** stores of the zone by rating:
  `round(pop × r / Σr)` (Java half-up rounding). **Stock and price do not affect the split.**
  A store with no stock still "absorbs" its customers (they are lost).
* `pool = round(customers × demandPerCustomer)`; `willing = round(pool × max(0, 1 − p/R))`,
  `R = k × average listed supplier price` (k = 3 default; Default map R ≈ 65.57).
* Shared shelf across a store's zones: proportional whole-unit allocation, leftovers by largest
  remainder, ties to the lower zone id.
* Unpriced stock sells at 0 (customers take it free) — revenue 0 but it counts as sales at price 0
  in the zone average.
* Fulfilment term: `(sold/willing − 0.8) × (0.02 if ≥ 0 else 0.05)`; zero if willing = 0.
  **Pricing at/above R gives willing = 0 → no stockout penalty** (useful before the first
  delivery, which can never happen before tick 2).
* Price term: per zone with ≥ 2 *selling* stores, sales-weighted average price;
  `Σ_zones (units_z / units_total) × (avg_z − p)/avg_z × 0.05`.
* `newRating = clamp(old + fulfilment + price, 0.5, 5.0)`; one shared rating per store.
* Magnitudes: fulfilment ∈ [−0.04, +0.004] per tick; price term ±0.05 × relative gap per tick.
  In a 50-tick game ratings move ~±0.2–1.0 total; in long games they compound.

## 5. Score and standings

* `score = cash + shelf units × cheapest listed supplier price + Σ refund value of QUEUED/ACTIVE`
  [M][T]. Auction spend is sunk (no resale value). Final leaderboard frozen at the last tick [M].
* Competition = **3 scored rounds, summed** [slides 1, 25]. Combined standings first sort by the
  **worst classification across rounds** (unclassified → DNQ → DNS → DSQ), then total score [M].
  ⇒ **winning ≥ 1 store in every round is mandatory**; one DNQ ranks you below every clean team.
* Top 7 pitch (10 min + 5 Q&A); final = 0.70 × competition points + 0.30 × pitch points on the
  ladder 100/90/…/40 [slide 26].

## 6. Operational limits [M]

1 000 req/s per team (burst 2 000), writes 100/s (burst 200); SSE reconnects 12/min per team;
one stream per key (a new one replaces the old); stream lifetime 30 min, heartbeat 15 s;
`tickIntervalMs` ≥ 500 and `auctionRoundDurationSeconds` ≥ 1 for local games.

## 7. Live verification log

| Run (local, Default map) | What it verified |
|---|---|
| `runs/*-first` (baseline vs 3 reference bots, 50 ticks @500 ms) | contract timing, cancel-trick refund, score composition each tick, cap probe message, endgame (final score = cash) |
| `runs/*-zp8` (8 seats, ZONE_PARALLEL) | parallel auction handling, 3 concurrent py bots without errors |
| `runs/*-trickab*` (tournament, seat rotation) | cancel trick on vs off (see HANDOFF.md results) |
| `runs/*-hidden1`, `runs/*-hidden2` (non-default settings, bots told nothing) | online inference of demandPerCustomer, k, cancel penalty, game length (HANDOFF.md §5b) |
| `arena.latency` on localhost | `localhost` name → 0.26–2 s spikes on new connections (server is IPv4-only); use `127.0.0.1` |
