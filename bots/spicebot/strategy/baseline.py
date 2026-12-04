"""Baseline strategy: a correct, robust, *parameterized* starting point — not the final bot.

Every rule below is derived from docs/GAME_MANUAL.md and verified server behaviour
(docs/research/GAME_MECHANICS_VERIFIED.md).  Ideas for improving each part are in
docs/research/IDEAS_DOSSIER.md.

AUCTION
  * Value each store from its zones' populations, expected competition and shelf
    capacity (myopic profit/tick at the optimal price x remaining ticks x haircut).
  * Snipe (spicebot/sniper.py, dedicated thread + warm sync connection): a pre-final bid that
    leaves room for one answer after the cooldown, then the final word ``margin`` ms before the
    (never-extended) deadline; margin adapts to the measured RTT, deadline uses a conservative
    server-clock offset.  The strategy only sets caps and priorities (feed_sniper).
  * Never end the auction with zero stores (DNQ ranks below every unclassified team
    in the combined standings): escalate the cap when few rounds remain.
PLAYING
  * Price = argmax over integer prices of (p - v) * min(willing(p), expected stock),
    using the *exact* customer split from public ratings/owners.  v = replacement cost,
    or the inventory score value on the final tick.
  * Supply: keep per-tick deliveries ~= expected sales, cheapest supplier with free
    capacity, duration capped by game end; "cancel trick" (cancel an ACTIVE contract one
    tick before its last delivery: refund 80% of 2 ticks for 1 forgone delivery).
  * Cancel QUEUED contracts that failed two activation attempts (refund 80%, avoids a
    0-refund expiry) and bid +1 at that supplier next time.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, fields, replace
from typing import Any

from spicebot import econ
from spicebot.client import ApiError, UncertainWrite
from spicebot.sniper import Sniper, SniperConfig
from spicebot.estimate import (DemandEstimator, LiveContract, SalesObs, infer_penalty_percent,
                               revenue_consistent)
from spicebot.state import AuctionRound, Contract, Store
from spicebot.strategy.base import Strategy


@dataclass
class BaselineParams:
    # --- auction
    value_haircut: float = 0.5  # fraction of the naive store value we are willing to pay
    reserve_cash: int = 20_000  # never bid below this cash buffer (supply needs prepaid cash)
    bid_increment_frac: float = 0.02
    # sniper timing (spicebot/sniper.py): aim margin = clamp(2 x p90 RTT + safety, min, max)
    snipe_min_margin_ms: float = 30.0
    snipe_max_margin_ms: float = 400.0
    snipe_safety_ms: float = 25.0
    must_win_rounds_left: int = 3  # escalate when we own 0 stores and <= N rounds remain
    must_win_cap_frac: float = 0.6  # of (balance - reserve) when escalating
    # --- pricing
    price_discount: int = 0  # subtract from the myopic optimum (rating building)
    # --- supply
    use_cancel_trick: bool = True
    min_order_qty: int = 5
    cash_buffer: int = 2_000
    max_supplier_premium: int = 3
    stock_buffer_frac: float = 0.1  # keep ~10% of expected sales on the shelf after shopping:
    #   absorbs estimation error AND makes sales observations un-censored (needed to learn demand)
    # --- online learning of hidden settings (demand/customer, elasticity k, cancel penalty)
    explore_ticks: int = 6  # alternate price +/- delta on the first N ticks with stock (identifies k)
    explore_delta_frac: float = 0.06
    # --- C001: no stock -> post an unsellable price. The fulfilment penalty is measured against
    # *willing* demand (GAME_MANUAL "How Ratings Work"): price >= R => willing 0 => no penalty;
    # only actual sales set the zone average, and there is nothing to sell anyway.
    hold_price_until_stock: bool = False
    reestimate_every: int = 5  # once confident, re-fit every N ticks


class BaselineStrategy(Strategy):
    name = "baseline"

    def __init__(self, ctx):
        super().__init__(ctx)
        known = {f.name for f in fields(BaselineParams)}
        unknown = set(ctx.params) - known
        if unknown:
            raise ValueError(f"unknown baseline params: {sorted(unknown)}")
        self.p = BaselineParams(**ctx.params)
        self.sniper: Sniper | None = None
        self.seen_rounds: set[int] = set()
        self.supplier_premium: dict[int, int] = {}
        self.pending: list[dict[str, Any]] = []  # submitted this tick, not yet in SSE
        self.cancelled_ids: set[int] = set()
        # online learning state
        self.demand_est: DemandEstimator | None = None
        self.demand_confident = False
        self.pending_obs: dict[int, dict[str, Any]] = {}  # store -> prediction made at tick t
        self.pending_obs_tick: int | None = None
        self.prev_revenue: int | None = None
        self.penalty_known = False
        self.explore_count = 0

    # ------------------------------------------------------------ helpers
    @property
    def s(self):
        return self.ctx.state

    def now_ms(self) -> int:
        return int(time.time() * 1000)

    def T(self) -> int:
        """Planning horizon: exact if announced, else the online belief (estimate.HorizonBelief)."""
        return self.ctx.settings.horizon.plan_T()

    def avg_w(self) -> float:
        return econ.average_wholesale(self.s.supplier_prices())

    def contract_cap(self) -> int:
        return self.ctx.settings.max_contract_duration or econ.max_contract_duration(
            self.T(), self.ctx.settings.max_contract_fraction)

    def trick_enabled(self, d: int | None = None) -> bool:
        """The cancel trick pays only while 2*(1-penalty) of refund beats the cost of the forgone
        unit's replacement (~d/(d-1)); with a high penalty it must be switched off."""
        d = d or self.contract_cap()
        if not self.p.use_cancel_trick or d < 3:
            return False
        keep = 1 - self.ctx.settings.econ.cancel_penalty_percent / 100
        return 2 * keep > d / (d - 1)

    def unit_cost(self) -> float:
        prices = self.s.supplier_prices()
        if not prices:
            return 0.0
        d = self.contract_cap()
        pen = self.ctx.settings.econ.cancel_penalty_percent
        mult = econ.unit_cost_multiplier(d, d - 2, pen) if self.trick_enabled(d) \
            else econ.unit_cost_multiplier(d, None) if d >= 2 else 2.0
        return min(prices) * mult

    def owned_count(self) -> int:
        return len(self.s.my_stores())

    def max_stores(self) -> int:
        return int(self.s.auction_settings.get("maxStoresPerTeam", 2))

    # ------------------------------------------------------- valuation
    def expected_pool(self, store: Store, zone_names: list[str] | None = None) -> float:
        """Expected max-demand units/tick for a store, before price elasticity."""
        s = self.s
        e = self.ctx.settings.econ
        zones = set(zone_names or []) or store.zones
        n_stores = max(1, len(s.stores))
        n_teams = max(1, s.n_teams or 8)
        own_ratio = min(1.0, n_teams * self.max_stores() / n_stores)
        if not zones:  # unknown topology: average population per store
            total_pop = sum(z.population for z in s.zones.values())
            return total_pop / n_stores / own_ratio * e.demand_per_customer
        avg_per_zone = max(1.0, sum(len(st.zones) for st in s.stores.values() if st.zones) /
                           max(1, len(s.zones))) if not s.topology_complete else None
        pool = 0.0
        for zn in zones:
            z = s.zones.get(zn)
            if z is None:
                continue
            members = len(z.store_ids) if s.topology_complete and z.store_ids else (avg_per_zone or 3.0)
            owned_est = max(1.0, members * own_ratio)
            pool += z.population / owned_est
        return pool * e.demand_per_customer

    def store_value(self, store: Store, zone_names: list[str], shelf: int) -> float:
        R = econ.reservation_price(self.avg_w(), self.ctx.settings.econ.elasticity_k)
        c = self.unit_cost()
        if R <= c:
            return 0.0
        pool = self.expected_pool(store, zone_names)
        units = pool * (R - c) / (2 * R)
        price = (R + c) / 2
        if units > shelf:  # capacity-bound: raise price until demand == shelf
            units = shelf
            price = R * (1 - shelf / pool)
        per_tick = max(0.0, (price - c) * units)
        return per_tick * max(0, self.T() - 2) * self.p.value_haircut

    # ----------------------------------------------------------- AUCTION
    async def on_start(self) -> None:
        if self.s.phase in ("LOBBY", "AUCTION", "UNKNOWN"):
            st = self.s.auction_settings
            cfg = SniperConfig(inc_frac=self.p.bid_increment_frac,
                               min_margin_ms=self.p.snipe_min_margin_ms,
                               max_margin_ms=self.p.snipe_max_margin_ms,
                               safety_ms=self.p.snipe_safety_ms,
                               broadcast_delay_ms=float(st.get("pollIntervalMs", 250)),
                               cooldown_ms=float(st.get("bidCooldownMs", 500)))
            c = self.ctx.client
            self.sniper = Sniper(c.base_url, c.api_key, cfg,
                                 on_record=lambda r: self.ctx.rec.note("snipe", **r))
            self.sniper.start()

    def stop_sniper(self) -> None:
        if self.sniper is not None:
            self.sniper.stop()
            self.sniper = None

    async def on_auction_event(self, rnd: AuctionRound) -> None:
        if self.sniper is not None and rnd.status == "OPEN" and rnd.round_id not in self.seen_rounds:
            self.seen_rounds.add(rnd.round_id)
            dur_ms = int(self.s.auction_settings.get("roundDurationSeconds", 10)) * 1000
            self.sniper.observe_open(rnd.ends_at_ms, dur_ms, self.s.last_event_recv_ms or self.now_ms())
        if rnd.status == "CLOSED":
            if self.sniper is not None:
                self.sniper.remove(rnd.round_id)
            # Ownership is only authoritative in /game/state (fallback awards!).
            try:
                self.s.apply_game_state(await self.ctx.client.state())
            except Exception as e:  # pragma: no cover - network
                self.ctx.log.warning("state refresh failed: %r", e)
            await self.price_owned_stores_early()
        self.feed_sniper()

    def bid_cap(self, rnd: AuctionRound) -> int:
        s = self.s
        if self.owned_count() >= self.max_stores():
            return 0
        store = s.store_by_name(rnd.store_name)
        if store is None:
            return 0
        value = self.store_value(store, rnd.zone_names, rnd.shelf_capacity)
        spendable = s.balance - self.p.reserve_cash
        cap = min(value, spendable)
        rounds_left = max(0, len(s.stores) - len(s.closed_auctions))
        if self.owned_count() == 0 and rounds_left <= self.p.must_win_rounds_left:
            cap = max(cap, spendable * self.p.must_win_cap_frac)
        return int(max(0, cap))

    def feed_sniper(self) -> None:
        """Give the sniper a cap and a priority for every open round; it decides the timing.

        Bids do not reserve cash or store slots across open rounds (ZONE_PARALLEL), so: pursue at
        most `free slots` rounds (best surplus first) and never let the sum of our leading bids
        exceed spendable cash (an unpayable leading bid at close silently falls back to a rival).
        """
        if self.sniper is None:
            return
        s = self.s
        me = s.team_name
        min_bid = int(s.auction_settings.get("minBid", 1))
        leading = [r for r in s.auctions.values() if r.leader == me]
        free_slots = self.max_stores() - self.owned_count() - len(leading)
        committed = sum(r.high_bid for r in leading)
        spendable = s.balance - self.p.reserve_cash - committed
        ranked = []
        for r in s.auctions.values():
            cap = min(self.bid_cap(r), spendable + (r.high_bid if r.leader == me else 0))
            ranked.append((cap - r.high_bid, r, cap))
        ranked.sort(key=lambda x: -x[0])
        pursued = 0
        for surplus, r, cap in ranked:
            mine = r.leader == me
            if not mine:
                if pursued >= max(0, free_slots):
                    cap = 0
                else:
                    pursued += 1
            self.sniper.update(r.round_id, r.ends_at_ms, r.high_bid, mine, int(max(0, cap)), min_bid,
                               priority=surplus)

    async def on_auction_poll(self, now_ms: int) -> None:
        self.feed_sniper()  # balance/ownership/caps change; the sniper thread does the timing

    async def on_finished(self) -> None:
        self.stop_sniper()

    async def price_owned_stores_early(self) -> None:
        """Stock with no price sells for free: price every owned store immediately."""
        for st in self.s.my_stores():
            if st.price is None:
                await self.set_price(st, self.empty_shelf_price(self.initial_price()))

    HOLD_PRICE = 1_000_000  # API maximum; >= any reservation price

    def empty_shelf_price(self, normal: int) -> int:
        """Price to post when the store will have no stock at the next shopping (C001)."""
        return self.HOLD_PRICE if self.p.hold_price_until_stock else normal

    def initial_price(self) -> int:
        R = econ.reservation_price(self.avg_w() or 20.0, self.ctx.settings.econ.elasticity_k)
        return max(1, int((R + self.unit_cost()) / 2))

    async def set_price(self, st: Store, price: int) -> None:
        price = max(1, min(1_000_000, int(price)))
        if st.price == price:
            return
        try:
            await self.ctx.client.set_price(st.id, price)
            st.price = price
        except (ApiError, UncertainWrite) as e:
            self.ctx.log.warning("set_price %s on %s failed: %s", price, st.id, e)

    # ----------------------------------------------------------- PLAYING
    async def on_playing_start(self) -> None:
        self.stop_sniper()
        await self.price_owned_stores_early()
        await self.on_tick(self.s.tick)

    def my_customers(self, st: Store) -> list[int]:
        """Exact per-zone customer counts for my store next tick: the split depends only on the
        ratings/owners published after this tick (fixed during shopping), not on prices."""
        s = self.s
        out = []
        for zn in sorted(st.zones, key=lambda n: (s.zones[n].id or 0) if n in s.zones else 0):
            z = s.zones.get(zn)
            if z is None:
                continue
            members = [s.stores[i] for i in sorted(z.store_ids) if i in s.stores and s.stores[i].owner]
            if st.id not in {m.id for m in members}:
                members.append(st)
            cust = econ.split_customers(z.population, [m.rating for m in members])
            out.append(cust[[m.id for m in members].index(st.id)])
        return out

    def my_pools(self, st: Store) -> list[int]:
        """Per-zone demand pools = customers x demandPerCustomer (the latter learned online)."""
        dpc = self.ctx.settings.econ.demand_per_customer
        return [econ.demand_pool(c, dpc) for c in self.my_customers(st)]

    def willing(self, pools: list[int], price: int) -> int:
        k = self.ctx.settings.econ.elasticity_k
        return sum(econ.willing_demand(p, price, self.avg_w(), k) for p in pools)

    def choose_price(self, pools: list[int], stock: int | None, unit_value: float) -> int:
        R = econ.reservation_price(self.avg_w(), self.ctx.settings.econ.elasticity_k)
        best, best_val = 1, -math.inf
        for price in range(1, max(2, int(R)) + 1):
            w = self.willing(pools, price)
            sold = w if stock is None else min(w, stock)
            val = (price - unit_value) * sold
            if val > best_val:
                best, best_val = price, val
        return max(1, best - self.p.price_discount)

    def deliveries_next_tick(self, st: Store, t: int) -> int:
        q = sum(c.qty for c in self.s.live_contracts_for(st.id)
                if c.status == "ACTIVE" and c.end_tick >= t + 1 and c.id not in self.cancelled_ids)
        free = (st.shelf_capacity or 0) - st.inventory
        return max(0, min(q, free))

    def planned_last_delivery(self, c: Contract) -> int:
        if self.trick_applies(c):
            return c.end_tick - 1
        return c.end_tick

    def trick_applies(self, c: Contract) -> bool:
        if not self.trick_enabled(c.duration):
            return False
        if c.end_tick > self.T() - 3:  # no cheap replacement can cover the end any more
            return False
        start = c.start_tick if c.start_tick is not None else (c.end_tick - c.duration + 1)
        return c.duration - ((c.end_tick - 1) - start) >= 2

    # ------------------------------------------------------- online learning
    def my_revenue(self) -> int | None:
        for e in self.s.leaderboard:
            if e.get("teamName") == self.s.team_name:
                return int(e["totalRevenue"])
        return None

    def learn_from_tick(self, t: int) -> None:
        """Turn the predictions made at tick t-1 into sales observations, re-fit dpc/k and
        infer the cancel penalty.  Runs before any action of tick t."""
        st = self.ctx.settings
        st.horizon.observe_tick(t)
        if not st.learn:
            return
        rev = self.my_revenue()
        if self.demand_est is None and self.s.suppliers:
            e = st.econ
            self.demand_est = DemandEstimator(self.avg_w(), e.demand_per_customer, e.elasticity_k)
        # 1) sales observations (validated against the team's revenue delta)
        if (self.demand_est is not None and self.pending_obs and self.pending_obs_tick == t - 1
                and rev is not None and self.prev_revenue is not None):
            obs = []
            for sid, o in self.pending_obs.items():
                store = self.s.stores.get(sid)
                if store is None or o["stock"] <= 0:
                    continue
                sold = o["stock"] - store.inventory
                if not 0 <= sold <= o["stock"]:
                    obs = []
                    break
                obs.append(SalesObs(t, sid, o["price"], o["customers"], sold,
                                    censored=store.inventory == 0))
            if obs and revenue_consistent(rev - self.prev_revenue, [(o.price, o.sold) for o in obs]):
                for o in obs:
                    self.demand_est.add(o)
                n = len(self.demand_est.obs)
                if not self.demand_confident or n % self.p.reestimate_every == 0:
                    est = self.demand_est.estimate()
                    if est.confident or est.n_exact == 0:
                        # confident fit, or "sold nothing at this price" -> k pulled below p/w
                        st.econ = replace(st.econ, demand_per_customer=est.dpc, elasticity_k=est.k)
                    self.demand_confident = est.confident
                    self.ctx.rec.note("demand_estimate", tick=t, dpc=round(est.dpc, 4), k=round(est.k, 4),
                                      n_exact=est.n_exact, n_prices=est.n_prices,
                                      rms=round(est.rms, 3), confident=est.confident)
            elif obs:
                self.ctx.rec.note("obs_rejected", tick=t, rev_delta=rev - self.prev_revenue,
                                  predicted=sum(o.price * o.sold for o in obs))
        self.prev_revenue = rev
        self.pending_obs = {}
        # 2) cancel penalty: score - cash - shelf*min price == sum of refunds(penalty)
        if not self.penalty_known and self.s.contracts and self.s.suppliers:
            score = self.s.my_score()
            if score is not None:
                pen = infer_penalty_percent(
                    score, self.s.balance, sum(x.inventory for x in self.s.my_stores()),
                    min(self.s.supplier_prices()),
                    [LiveContract(c.offered_price, c.qty, c.duration, c.end_tick, c.start_tick)
                     for c in self.s.contracts.values()], t)
                if pen is not None:
                    st.econ = replace(st.econ, cancel_penalty_percent=pen)
                    self.penalty_known = True
                    self.ctx.rec.note("penalty_inferred", tick=t, penalty_percent=pen,
                                      cancel_trick=self.trick_enabled())

    def explore(self, price: int) -> int:
        """Alternate +/- delta around the optimum for the first ticks: two distinct prices make
        the elasticity k identifiable (cf. cwiBroker's two probe tariffs)."""
        if not self.ctx.settings.learn or self.explore_count >= self.p.explore_ticks:
            return price
        delta = max(2, round(price * self.p.explore_delta_frac))
        self.explore_count += 1
        return max(1, price + (delta if self.explore_count % 2 else -delta))

    async def on_tick(self, tick: int) -> None:
        s = self.s
        t = tick
        self.pending = []
        if not s.suppliers:
            return
        self.learn_from_tick(t)
        T = self.T()
        try:  # usedCapacity changes every tick (ACTIVE contracts only)
            s.apply_suppliers(await self.ctx.client.suppliers())
        except Exception as e:  # pragma: no cover
            self.ctx.log.warning("suppliers refresh failed: %r", e)
        await self.cancel_contracts(t)
        min_price = min(s.supplier_prices())
        for st in s.my_stores():
            if st.shelf_capacity is None:
                try:
                    s.apply_store_detail(await self.ctx.client.store(st.id))
                except Exception:
                    continue
            pools = self.my_pools(st)
            if not pools:
                continue
            # --- price for the shopping of tick t+1
            stock_next = st.inventory + self.deliveries_next_tick(st, t)
            final = t + 1 >= T
            unit_value = float(min_price) if final else self.unit_cost()
            ideal_price = self.choose_price(pools, None, self.unit_cost())
            if stock_next > 0:
                price = self.choose_price(pools, stock_next, unit_value)
                if not final:
                    price = self.explore(price)
            else:  # nothing to sell: keep the long-run price, or hold an unsellable one (C001)
                price = self.empty_shelf_price(ideal_price)
            await self.set_price(st, price)
            if st.price is not None:  # remember the prediction to learn from tick t+1
                self.pending_obs[st.id] = {"price": st.price, "stock": stock_next,
                                           "customers": self.my_customers(st)}
            # --- supply for ticks >= t+2 (expected sales + a small buffer, minus excess stock)
            if t + 2 > T:
                continue
            sales = self.willing(pools, ideal_price)
            buffer = self.p.stock_buffer_frac * sales
            carry = max(0.0, stock_next - self.willing(pools, price))  # expected leftover after t+1
            # stock at the t+2 shopping = carry + delivery; aim for sales + buffer
            target = int(round(min(st.shelf_capacity or 0, max(0.0, sales + buffer - carry))))
            await self.plan_supply(st, t, target)
        self.pending_obs_tick = t

    async def cancel_contracts(self, t: int) -> None:
        for c in list(self.s.contracts.values()):
            if c.id in self.cancelled_ids:
                continue
            reason = None
            if c.status == "ACTIVE" and self.trick_applies(c) and t == c.end_tick - 1:
                reason = "cancel-trick"
            elif c.status == "QUEUED" and t >= (c.end_tick - c.duration) + 2 and t < c.end_tick:
                reason = "stuck-queue"
                self.supplier_premium[c.supplier_id] = min(
                    self.p.max_supplier_premium, self.supplier_premium.get(c.supplier_id, 0) + 1)
            if reason is None:
                continue
            try:
                await self.ctx.client.cancel_contract(c.id)
                self.cancelled_ids.add(c.id)
                self.ctx.rec.note("cancel", contract=c.id, reason=reason, tick=t)
            except (ApiError, UncertainWrite) as e:
                self.ctx.log.info("cancel %s failed: %s", c.id, e)

    def coverage(self, st: Store, x: int) -> int:
        q = 0
        for c in self.s.live_contracts_for(st.id):
            if c.id in self.cancelled_ids:
                continue
            if x <= self.planned_last_delivery(c):
                q += c.qty
        for p in self.pending:
            if p["store"] == st.id and x <= p["last"]:
                q += p["qty"]
        return q

    async def plan_supply(self, st: Store, t: int, target: int) -> None:
        s = self.s
        T = self.T()
        shortfall = target - self.coverage(st, t + 2)
        if shortfall < max(self.p.min_order_qty, 1):
            return
        d = min(self.contract_cap(), T - t)
        if d < 2:
            return
        reserved = {}
        for p in self.pending:
            reserved[p["supplier"]] = reserved.get(p["supplier"], 0) + p["qty"]
        candidates = sorted(s.suppliers.values(),
                            key=lambda sp: (sp.price + self.supplier_premium.get(sp.id, 0), -sp.free))
        for sp in candidates:
            free = sp.free - reserved.get(sp.id, 0)
            qty = min(shortfall, free, sp.capacity)
            if qty < max(self.p.min_order_qty, 1):
                continue
            offer = sp.price + self.supplier_premium.get(sp.id, 0)
            cash = s.balance - self.p.cash_buffer
            dd = d
            while dd >= 2 and offer * qty * dd > cash:
                dd -= 1
            if dd < 2:
                qty = cash // (offer * 2) if offer > 0 else 0
                dd = 2
                if qty < max(self.p.min_order_qty, 1):
                    return
            try:
                await self.ctx.client.submit_contract(sp.id, st.id, qty, offer, dd)
                s.balance -= offer * qty * dd
                last = t + dd - 1 if (self.trick_enabled(dd) and t + dd <= T - 3) else t + dd
                self.pending.append({"store": st.id, "supplier": sp.id, "qty": qty, "last": last})
                shortfall -= qty
            except ApiError as e:
                self.ctx.log.info("contract at supplier %s rejected: %s", sp.id, e)
                if e.status == 429:
                    return
            except UncertainWrite as e:
                self.ctx.log.warning("contract outcome unknown: %s", e)
                return
            if shortfall < max(self.p.min_order_qty, 1):
                return
