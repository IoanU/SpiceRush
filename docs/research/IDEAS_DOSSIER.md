# Ideas dossier — per game feature

Inputs: the manual (authority), `GAME_MECHANICS_VERIFIED.md`, `SLIDES_ANALYSIS.md`, and the
write-ups in `SOURCES.md` (tags like [TACSCM-06] point there).
Status legend: ✅ in `spicebot/strategy/baseline.py` · 🧪 needs an experiment · 💡 idea only.
Priority: **P0** = must have for the competition, **P1** = likely large gain, **P2** = refinement.

The game decomposes into 8 features. For each: how it maps to known competitions (similarity),
what the write-ups teach, and concrete ideas.

---

## 0. The objective, restated (drives every decision)

* Per round: `net worth = cash + shelf × min supplier price + live-contract refund value`.
  Auction money is sunk. Combined standings: **worst classification across the 3 rounds first,
  then the sum of scores**; then a pitch for the top 7 (30%).
* ⇒ Priority order: (1) **never DNQ/DNS** (own ≥1 store every round, stay connected),
  (2) **consistent** high net worth in all three rounds (a crash in one round is fatal),
  (3) maximize profit/tick × ticks, (4) pitch material.
* In our local runs a sane bot turns 100k into 250–350k in 50 ticks on the Default map
  (slides illustrate ~110–130k/round, so the real competition is probably more crowded:
  ~20 teams, more stores per zone). Profit scales with **customers per store**, which is decided
  by the auction + ratings, and with **margin**, which is decided by supply cost + price.

---

## 0b. Hidden game settings — the bot must adapt to ANY values (user requirement)

The organizers may never announce playingTicks, tick interval, demand per customer, k, rating
scales, cancel penalty or the contract fraction; only `auctionSettings` and the map are readable.
Implemented in `spicebot/estimate.py` (tests: `bots/tests/test_estimate.py`) and wired into the
baseline (`learn_from_tick`):

| Setting | How it is learned | Fallback while unknown |
|---|---|---|
| demandPerCustomer + k | regression of own sales on (customers, price), exact rounded model refine; sales cross-checked with Δ totalRevenue; price exploration ±6% on the first 6 stocked ticks; 10% stock buffer keeps observations un-censored | defaults 1.5 / 3 |
| k when priced above R | zero sales with stock ⇒ `k ≤ p/w` ⇒ estimate pulled down ⇒ price drops next tick | — |
| cancel penalty | exact solve of `score − cash − shelf·min price = Σ refund(π)` | 20%; cancel trick auto-disabled when `2(1−π) ≤ d/(d−1)` |
| playingTicks | contract-cap probe → range `[N/f, (N+1)/f)`, planning at its 80% quantile; ticks seen as lower bound; if the game outlives the range (wrong f), geometric fallback | `--prior-playing-ticks` (50) during the auction |
| contract cap | probe (exact) | — |
| initial rating, auction settings, map | read from the API | — |

Open: rating scales / fulfilment target (only matter once pricing invests in rating), the
tick interval (measure from tick arrivals), and auction valuation before any observation
(uses priors — prefer robust, low-commitment bids).

## 1. Auction for outposts

**Mechanics:** ascending, first-price (winner pays own bid), hard close (no extension), 500 ms
attempt cooldown, leader cannot raise, no cash reservation across rounds, store cap per team
(default 2), unbid stores stay unowned, SEQUENTIAL or ZONE_PARALLEL (batch closes by descending
high bid, fallback to lower bids if the top bidder can't pay / is capped).

**Similar competitions & lessons**

| Source | Similarity | Lesson |
|---|---|---|
| eBay hard close [ROTH] | **high** — exactly a fixed deadline | Sniping is equilibrium behaviour; the risk is the bid not arriving in time. |
| Sequential auctions w/ budgets [AFTERNOON] | **high** — sequential rounds, budgets, unit cap | Prices tend to decline in later rounds; not guaranteed with ≥3 bidders. |
| Battlecode 2021 vote auction [BC21-MUSK] | medium — repeated sealed-ish bids vs same opponents | Learn the opponents' bid level online and bid just above it. |
| TAC Travel [ROXY][SAA] | medium — simultaneous ascending auctions (≈ ZONE_PARALLEL) | Predict clearing prices (simulate the auction) then optimize bids; manage exposure. |
| IMC Prosperity reserve-price/crowd games [PROSP3] | medium — payoff depends on what the crowd bids | Model the crowd, but do not out-think it: the winners over-estimated others and over-bid. |
| TAC SCM across games [TACSCM-06] | medium — same opponents across rounds | After round 1, fit opponent behaviour from logs and adapt in rounds 2–3. |

**Ideas**

1. ✅ **P0 Must-win guard.** Own 0 stores and ≤ N rounds left → escalate the cap. Tune N with the
   scarcity ratio (idea 3). Also guard against *fallback losses*: a "won" round can be awarded to
   someone else if we can't pay at close → never let total leading bids exceed cash.
2. ✅ **P0 Value-based cap** from exact formulas: expected customers = Σ_zones pop / expected
   owned stores in zone; margin at the optimal price `(R−c)²/(4R)` per pool unit; capped by shelf
   capacity; × remaining ticks × haircut. 🧪 calibrate the haircut against realized store profit
   (flight records give realized revenue per store).
3. 💡 **P1 Scarcity ratio** `ρ = teams × cap / stores` (teams from roster, stores from
   `/game/state`). ρ < 1 ⇒ leftovers exist ⇒ be patient, buy late and cheap (we won stores for
   1–2 credits locally). ρ ≥ 1 ⇒ contested ⇒ secure the first store earlier.
4. 💡 **P1 Marginal (portfolio) value**: two stores in the *same* zone split that zone's customers
   between themselves (our first match: both stores in Sandsong Ridge). Value the *next* store
   given what we already own (complements across zones > substitutes in one zone), and count the
   customers it takes **from rivals** (Σr grows).
5. 💡 **P1 Topology before bidding**: `GET /game/map` on uploaded maps returns every store's zones
   and capacity → full valuation of all stores before round 1 → plan which 2 stores to target and
   how much to save for later rounds (a knapsack over the auction order as it unfolds).
6. ✅ **P0 Sniping with latency/skew control.** Bid `high + max(1, 2%)` ~1.5 s before the deadline,
   re-bid after the cooldown if outbid; estimate skew from the first event of each round.
   🧪 measure RTT to the production server on Sunday morning and set `snipe_lead_ms`/`min_lead_ms`
   accordingly (a bid landing after the deadline is just a 409).
7. 💡 **P2 Counter-snipers**: if a rival always snipes at T−x ms, bid at T−x−cooldown so they must
   answer under the cooldown; or make an early "anchor" bid on stores we value highly to deter
   naive bots (the reference bot only bids when not leading).
8. 💡 **P1 ZONE_PARALLEL**: rounds close in descending high-bid order; a cheap round closing late can
   fall back to us if leaders got capped/broke earlier in the same batch → bid small on several
   cheap rounds when we still need stores. Never lead more rounds than free slots.
9. 💡 **P2 Opponent model across rounds**: every `auction` event is public (high bid, leader per
   update) → after round 1, per-rival histograms of bid timing and increments; feed into 6–8.
10. 💡 **P2 Denial value**: a cheap store in a zone where a strong rival already sits dilutes
    their customers; worth a few credits late in the auction.

---

## 2. Supply procurement (drills: listed price, shared capacity, priority queue)

**Mechanics:** prepaid contracts; queue sorted by offered price, must fit entirely; ACTIVE are
never displaced; activation before expiry (capacity freed only next tick); refund = remaining
ticks counted from startTick − 20%.

| Source | Similarity | Lesson |
|---|---|---|
| TAC SCM procurement [TACSCM-06][DM-VAL] | **high** — capacity-limited suppliers, rivals compete for them | Day-0 rush creates overcapacity; preemptive strategies; supplier model to predict availability; plan against a reference inventory trajectory. |
| Power TAC wholesale [PTAC-13] | medium | MDP-style planning of purchases ahead of need. |

**Ideas**

1. ✅ **P0 Pipeline planning**: contracts signed after tick t deliver from t+2; keep coverage for
   t+2 ≥ target, cheapest supplier with free capacity, duration = min(cap, T−t).
2. ✅ **P1 Cancel trick** (manual's refund formula): cancel ACTIVE at `endTick−1` → paid per unit
   1.133× instead of 1.25× at d=5 (≈ −9% unit cost). Verified live. Flag: `use_cancel_trick`.
   🧪 A/B result in HANDOFF.md.
3. ✅ **P0 Stuck-queue rescue**: QUEUED after 2 failed activations → cancel (80% back, instead of
   0 at endTick) and add +1 premium at that supplier next time.
4. 💡 **P1 Day-0 rush (tick 0 → 1)**: every bot rushes the cheapest drill when PLAYING starts. Options:
   (a) +1 over list at the cheapest supplier for tick-1 priority; (b) go straight to the
   2nd-cheapest uncontested one (19 vs 18 on Default ≈ +5.5%); (c) split. Decide from
   `usedCapacity` after tick 1. Our runtime already detects PLAYING before tick 1 (polls
   `/game/state` when no round is open) — submit in that window.
5. 💡 **P1 Supplier model** (TacTex supplier model): track `usedCapacity` per supplier per tick →
   infer rivals' total demand and when capacity frees (renewal cycles of length d). Predict which
   supplier will have room next tick; stagger our renewals across two suppliers to dodge the
   "expiry frees capacity only next tick" lag.
6. 💡 **P2 Capacity denial (preemption, cf. DeepMaize)**: holding cheap capacity forces rivals onto
   pricier drills (their unit cost ↑, their optimal price ↑, their rating ↓ vs ours). Only worth it
   if we can sell the units (shelf + demand) — otherwise overflow is lost. Simulate first.
7. 💡 **P2 Duration choice under uncertainty**: short contracts = flexibility (price/demand shifts),
   long = fewer queue risks and lower per-unit overhead (d/(d−1)). With the cancel trick, longer is
   nearly free to exit (refund ≈ remaining value − 20%).
8. 💡 **P1 Cash-aware sizing**: prepaid cost locks cash; early ticks are cash-constrained when the
   auction was expensive; size so that the first sales fund later contracts.

---

## 3. Shelf / inventory (shared shelf, overflow lost, deliveries before shopping)

| Source | Similarity | Lesson |
|---|---|---|
| Newsvendor / order-up-to (OR classic) | high | Order to expected demand at the chosen price; here demand is *almost deterministic*. |
| TAC SCM [TACSCM-06] | high | Inventory trajectory planning; endgame inventory management. |

**Ideas**

1. ✅ **P0 Deterministic demand**: after each tick we know every owned store's rating and owner
   (`zone-stats`) → next tick's customer split is **exact**; willing demand at our price is exact
   given k and demand/customer. Target deliveries = willing demand at the planned price.
2. 💡 **P1 Online estimation of organizer parameters** (k, demandPerCustomer) from observed sales
   (inventory deltas) on ticks without stockout; fall back to defaults (cf. [AHC-INT], [CWI] probes).
3. 💡 **P1 Two-tick lookahead**: supply decisions bind 2 ticks ahead → forecast ratings 2 ticks
   ahead with `econ.shop_tick` (rating drift is small and computable).
4. ✅ **P0 Overflow guard**: deliveries ≤ free space; never order more per tick than the shelf.

---

## 4. Pricing (one price per store, persistent)

**Mechanics:** willing = pool × (1 − p/R); customers split by rating, independent of price;
price affects rating via the sales-weighted zone average (only zones with ≥2 sellers).

| Source | Similarity | Lesson |
|---|---|---|
| Power TAC tariffs [PTAC-13] | **high** — retail price vs rivals, customer allocation | Evaluate ~100 candidate prices by predicted long-run utility (lookahead), act only if better than no-op. |
| cwiBroker [CWI] | **high** | Duopoly → TFT copying sustains high prices; oligopoly → competitive, demand curve estimated from two probe prices. |
| Algorithmic collusion [CALVANO] | medium | Repeated pricing bots drift to supra-competitive prices with punishments. |
| Prosperity market making [PROSP3] | low-medium | Robust "fair value" estimate; act on what you can explain. |

**Ideas**

1. ✅ **P0 Myopic optimum with stock**: `argmax_p (p − v) · min(willing(p), stock)`; v = replacement
   cost (or inventory score value on the final tick). Unconstrained it is ≈ (R + c)/2 (Default:
   ≈ 42–43). When stock is short it **rations by price** (keeps fulfilment ≥ 0.8 → no penalty).
2. ✅ **P1 Pre-delivery price = R** (C001 accepted +4.9%, champion param `hold_price_until_stock`) (willing demand 0 ⇒ no stockout penalty) on ticks before the
   first delivery; saves up to −0.04 rating per tick early (slide 11 shows ratings at 2.5–2.6 by
   tick 17 for someone who didn't). Currently the baseline posts the normal price → 🧪.
3. 💡 **P1 Rating as an investment** (long games): price below the zone average raises rating
   (+0.05 × relative gap per tick) → more customers from rivals next tick. Solve with a lookahead
   (TacTex-style candidate prices × simulated horizon using `econ.shop_tick`). In 50-tick games the
   effect is small; in 1 000+ tick games it compounds. The game length is announced by the
   organizers (and inferable via the cap probe).
4. 💡 **P2 Zone-average gaming**: the average uses *actual sales*; a rival selling at 0 (unpriced
   stock) drags the average down and hurts our price term. Where we are the only seller, the price
   term is 0 → price freely.
5. 💡 **P2 Tacit collusion in duopoly zones** [CWI]: if our only rival in a zone prices high, match
   (don't undercut); if they undercut, respond. Rival prices are hidden → infer them from their
   rating changes (idea 7.2).
6. ✅ **P0 Endgame dump**: final tick values unsold stock at the cheapest supplier price → price to
   maximize `p·sold + v·(stock−sold)`.

---

## 5. Ratings (fulfilment + relative price), the compounding loop

1. ✅ Fulfilment ≥ 0.8 of *willing* demand avoids the penalty — ration with price rather than
   running out.
2. 💡 **P1** Quantify rating ROI per tick with the exact model; decide when to "buy" rating with a
   lower price (only matters with long games or many rivals per zone).
3. 💡 **P2** Initial rating is configurable per game; read it from the first `zone-stats`.

## 6. Multi-zone outposts (shared stock, single rating)

1. ✅ Allocation is proportional to willing demand per zone (exact port in `econ.allocate_stock`).
2. 💡 **P1** Multi-zone stores reach more customers but face more rivals; their price term mixes
   zones (weighted by units sold in each). Value them explicitly in the auction (idea 1.4).

## 7. Opponent modelling & adaptation between rounds

| Source | Lesson |
|---|---|
| [TACSCM-06] | Adapt from past games vs the *same* opponents (they behave consistently game to game). |
| [BC25-JWU][BC25-SPAARK] | Analyse every loss; copy what top teams do. |
| [ANAC] | Simple robust strategies often beat elaborate opponent models. |

1. 💡 **P1** Per-team revenue per tick = Δ `totalRevenue` in `tick` events; combined with their
   stores' customer counts (exact, from `zone-stats`) gives a *volume × price* constraint.
2. 💡 **P2** Invert the rating update: Δrating − fulfilment term ≈ price term → reveals each rival's
   price relative to its zones' averages.
3. 💡 **P1** Between rounds (allowed by the rules): run `arena.analyze` on our flight record, check
   auction prices paid by rivals, supplier usage curves, then adjust parameters — with a regression
   run before reconnecting (see §9).

## 8. Cash & risk management

1. ✅ Reserve cash for supply when bidding (`reserve_cash`).
2. 💡 **P1** Never commit cash that could make a leading bid unpayable at close (fallback loss).
3. ✅ Contracts sized to available cash (duration shortened first, then quantity).

## 9. Engineering, robustness, testing process (from all postmortems)

1. ✅ **P0** Reconnect with backoff, full resync on every (re)connect, dedupe contract ids, treat
   network errors on writes as *uncertain* (reconcile from SSE) — slide 6 says exactly this.
2. ✅ **P0** Flight recorder: every event and write+response (`runs/**/bot-*.jsonl`), plus
   `arena.analyze` to read it tick by tick.
3. ✅ **P0** Automated matches + tournaments with seat rotation (`arena.match`, `arena.tournament`) —
   the `runmatches.py` lesson from Battlecode [BC25-SPAARK][BC25-JWU].
4. 💡 **P1** **Sparring zoo** (CodinGame/Halite lesson: self-play overfits): aggressive bidder,
   price-undercutter, capacity hoarder, the reference Go bot (`go:--contract-dur 5 …`), and older
   versions of our bot. Note the reference bot is very weak with default flags (see HANDOFF.md).
5. 💡 **P1** **Map zoo**: write a generator for map ZIPs (format in README "Maps"; config template in
   `game-server/src/main/resources/config/generation.json`) and upload via `/admin/map/upload` —
   the competition map is unknown and probably not Default (slide 11).
6. 💡 **P1** **Offline simulator** on top of `econ.shop_tick` (already exact for shopping/ratings;
   add contracts/queue/auction) → thousands of games/minute for parameter sweeps; validate parity
   against flight records before trusting it. Pick parameters in **flat robust regions**, not at
   the sweep maximum [PROSP3].
7. 💡 **P0** **Freeze discipline**: no untested change between rounds; always run one full local
   match + `pytest` before reconnecting [BC25-SPAARK][HALITE4].
8. 💡 **P1** Production checklist for Sunday: URL + key in a config file, clock-skew/RTT check,
   `--playing-ticks` from the organizers, laptop on power, wired network if possible,
   sleep disabled (Windows power plan), second laptop ready with the same commit.

## 10. Pitch (30% for the top 7)

💡 Keep a dated experiment log (hypothesis → tournament result → decision). The rubric rewards
strategy & reasoning, technical depth, interpretation of results and Q&A: the verified-mechanics
doc, the A/B tables and per-round flight-record analyses are exactly that material.
