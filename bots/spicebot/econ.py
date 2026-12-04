"""Exact Python ports of the server's economic formulas.

Every function here mirrors a specific piece of the Java game server so that the
bot (and an offline simulator) can predict outcomes *bit-for-bit*.  Source of
truth, in order: docs/GAME_MANUAL.md, then the server code it describes:

  * SimulationEngine.simulateShopping / allocateStock / updateRatings
  * ContractRefundCalculator.calculate
  * ScoringService.computeScoreBreakdown

Rounding matters: Java's ``Math.round(double)`` is ``floor(x + 0.5)`` (half-up),
which differs from Python's banker's ``round``.  Always use :func:`java_round`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

# --- Server defaults (GameProperties.java).  Real values come from the organizers;
# --- auction values are published in /game/state auctionSettings.
DEFAULT_DEMAND_PER_CUSTOMER = 1.5
DEFAULT_ELASTICITY_K = 3.0
DEFAULT_FULFILLMENT_TARGET = 0.8
DEFAULT_REWARD_SCALE = 0.02
DEFAULT_PENALTY_SCALE = 0.05
DEFAULT_RATING_DELTA_SCALE = 0.05
DEFAULT_MIN_RATING = 0.5
DEFAULT_MAX_RATING = 5.0
DEFAULT_INITIAL_RATING = 3.0
DEFAULT_CANCEL_PENALTY_PERCENT = 20
DEFAULT_MAX_CONTRACT_FRACTION = 0.1


def java_round(x: float) -> int:
    """Java ``Math.round(double)`` for finite values: ``floor(x + 0.5)``."""
    return math.floor(x + 0.5)


@dataclass(frozen=True)
class EconParams:
    demand_per_customer: float = DEFAULT_DEMAND_PER_CUSTOMER
    elasticity_k: float = DEFAULT_ELASTICITY_K
    fulfillment_target: float = DEFAULT_FULFILLMENT_TARGET
    reward_scale: float = DEFAULT_REWARD_SCALE
    penalty_scale: float = DEFAULT_PENALTY_SCALE
    rating_delta_scale: float = DEFAULT_RATING_DELTA_SCALE
    min_rating: float = DEFAULT_MIN_RATING
    max_rating: float = DEFAULT_MAX_RATING
    cancel_penalty_percent: int = DEFAULT_CANCEL_PENALTY_PERCENT
    max_contract_fraction: float = DEFAULT_MAX_CONTRACT_FRACTION


# ---------------------------------------------------------------------------
# Demand
# ---------------------------------------------------------------------------

def average_wholesale(supplier_prices: Iterable[float]) -> float:
    """Average *listed* supplier price for the product (drives reservation price)."""
    prices = list(supplier_prices)
    return sum(prices) / len(prices) if prices else 0.0


def reservation_price(avg_wholesale: float, k: float = DEFAULT_ELASTICITY_K) -> float:
    return k * avg_wholesale


def inventory_unit_value(supplier_prices: Iterable[int]) -> int:
    """Score value of one shelf unit: the *cheapest* listed supplier price."""
    prices = list(supplier_prices)
    return min(prices) if prices else 0


def split_customers(population: int, ratings: Sequence[float]) -> list[int]:
    """Customers each owned, participating store in a zone receives this tick.

    Mirrors ``round(zonePopulation * rating / sumRatings)``; counts are rounded
    independently, so their sum can differ from the population.
    """
    n = len(ratings)
    if n == 0:
        return []
    total = sum(ratings)
    if total > 0:
        return [java_round(population * r / total) for r in ratings]
    return [population // n] * n


def demand_pool(customers: int, demand_per_customer: float = DEFAULT_DEMAND_PER_CUSTOMER) -> int:
    """Max demand at price 0: ``round(customers * DEMAND_PER_CUSTOMER)``."""
    return java_round(customers * demand_per_customer)


def willing_fraction(price: float, avg_wholesale: float, k: float = DEFAULT_ELASTICITY_K) -> float:
    if avg_wholesale <= 0 or k <= 0:
        return 1.0
    return max(0.0, 1.0 - price / (k * avg_wholesale))


def willing_demand(pool: int, price: float, avg_wholesale: float, k: float = DEFAULT_ELASTICITY_K) -> int:
    return java_round(pool * willing_fraction(price, avg_wholesale, k))


def allocate_stock(stock: int, demand: Sequence[int]) -> list[int]:
    """Exact port of ``SimulationEngine.allocateStock``.

    Proportional whole-unit shares; leftovers go to the largest remainders, ties to
    the lower index (= lower zone id, since the server sorts a store's zones by id).
    """
    allocated = [0] * len(demand)
    total = sum(demand)
    if total == 0 or stock == 0:
        return allocated
    available = min(stock, total)
    leftover = available
    remainders = [0] * len(demand)
    for i, q in enumerate(demand):
        numerator = available * q
        allocated[i] = numerator // total
        leftover -= allocated[i]
        remainders[i] = numerator % total
    order = sorted(range(len(demand)), key=lambda i: (-remainders[i], i))
    for i in range(leftover):
        allocated[order[i]] += 1
    return allocated


# ---------------------------------------------------------------------------
# Ratings
# ---------------------------------------------------------------------------

def fulfillment_delta(demanded: int, sold: int, p: EconParams = EconParams()) -> float:
    if demanded <= 0:
        return 0.0
    f = sold / demanded
    if f >= p.fulfillment_target:
        return (f - p.fulfillment_target) * p.reward_scale
    return -(p.fulfillment_target - f) * p.penalty_scale


def clamp_rating(r: float, p: EconParams = EconParams()) -> float:
    return min(p.max_rating, max(p.min_rating, r))


# ---------------------------------------------------------------------------
# One full shopping + rating step (single product), mirroring simulateShopping.
# ---------------------------------------------------------------------------

@dataclass
class ShopStore:
    store_id: int
    rating: float
    price: int  # 0 when no price is set (goods are given away!)
    stock: int  # stock *after* this tick's deliveries
    zone_ids: list[int]  # zones this store serves
    owned: bool = True  # only owned (and participating) stores get customers


@dataclass
class ShopZone:
    zone_id: int
    population: int


@dataclass
class StoreTickResult:
    store_id: int
    customers: dict[int, int] = field(default_factory=dict)  # zone -> customers
    pool: dict[int, int] = field(default_factory=dict)  # zone -> max demand
    willing: dict[int, int] = field(default_factory=dict)  # zone -> willing demand
    sold: dict[int, int] = field(default_factory=dict)  # zone -> units sold
    revenue: int = 0
    stock_after: int = 0
    new_rating: float = 0.0

    @property
    def total_sold(self) -> int:
        return sum(self.sold.values())

    @property
    def total_willing(self) -> int:
        return sum(self.willing.values())


def shop_tick(zones: Sequence[ShopZone], stores: Sequence[ShopStore], avg_wholesale: float,
              p: EconParams = EconParams()) -> dict[int, StoreTickResult]:
    """Simulate steps 5 (shop) and 6 (re-rate) of a server tick for one product.

    Ratings used for the customer split are the ratings at the start of shopping
    (they are fixed during shopping), exactly as on the server.
    """
    by_id = {s.store_id: s for s in stores}
    results: dict[int, StoreTickResult] = {}
    # 1) customers + demand pools per (store, zone)
    for z in sorted(zones, key=lambda z: z.zone_id):
        members = [s for s in stores if s.owned and z.zone_id in s.zone_ids]
        if not members:
            continue
        cust = split_customers(z.population, [s.rating for s in members])
        for s, c in zip(members, cust):
            r = results.setdefault(s.store_id, StoreTickResult(s.store_id))
            r.customers[z.zone_id] = c
            r.pool[z.zone_id] = demand_pool(c, p.demand_per_customer)
    # 2) per store: willing demand, stock allocation across its zones
    sales: list[tuple[int, int, int, int]] = []  # (zone, store, qty, price)
    for sid, r in results.items():
        s = by_id[sid]
        zone_order = sorted(r.pool)
        frac = willing_fraction(s.price, avg_wholesale, p.elasticity_k)
        demand = []
        for zid in zone_order:
            w = java_round(r.pool[zid] * frac)
            r.willing[zid] = min(w, r.pool[zid])
            demand.append(min(w, r.pool[zid]))
        alloc = allocate_stock(s.stock, demand)
        for zid, take in zip(zone_order, alloc):
            r.sold[zid] = take
            if take:
                sales.append((zid, sid, take, s.price))
                if s.price > 0:
                    r.revenue += s.price * take
        r.stock_after = s.stock - sum(alloc)
    # 3) ratings: fulfillment + sales-weighted zone price comparison
    price_delta: dict[int, float] = {}
    zones_with_sales: dict[int, list[tuple[int, int, int]]] = {}
    for zid, sid, q, pr in sales:
        zones_with_sales.setdefault(zid, []).append((sid, q, pr))
    for zid, zs in zones_with_sales.items():
        if len({sid for sid, _, _ in zs}) < 2:
            continue
        units = sum(q for _, q, _ in zs)
        avg = sum(pr * q for _, q, pr in zs) / units
        if avg == 0:
            continue
        for sid, q, pr in zs:
            diff = (avg - pr) / avg
            weight = q / results[sid].total_sold
            price_delta[sid] = price_delta.get(sid, 0.0) + weight * diff * p.rating_delta_scale
    for sid, r in results.items():
        delta = fulfillment_delta(r.total_willing, r.total_sold, p) + price_delta.get(sid, 0.0)
        r.new_rating = clamp_rating(by_id[sid].rating + delta, p)
    return results


# ---------------------------------------------------------------------------
# Contracts and score
# ---------------------------------------------------------------------------

def max_contract_duration(playing_ticks: int, fraction: float = DEFAULT_MAX_CONTRACT_FRACTION) -> int:
    """``max(1, min(playingTicks, floor(playingTicks * fraction)))``."""
    return max(1, min(playing_ticks, math.floor(playing_ticks * fraction)))


def contract_refund(offered_price: int, quantity_per_tick: int, duration_ticks: int,
                    end_tick: int, start_tick: int | None, current_tick: int,
                    penalty_percent: int = DEFAULT_CANCEL_PENALTY_PERCENT) -> int:
    """Exact port of ``ContractRefundCalculator.calculate`` (cancel refund == score value)."""
    if start_tick is None and current_tick >= end_tick:
        return 0
    cost_per_tick = offered_price * quantity_per_tick
    original = cost_per_tick * duration_ticks
    remaining_ticks = duration_ticks
    if start_tick is not None:
        remaining_ticks = max(0, duration_ticks - (current_tick - start_tick))
    remaining_cost = cost_per_tick * remaining_ticks
    penalty = (remaining_cost // 100) * penalty_percent + (remaining_cost % 100) * penalty_percent // 100
    return max(0, min(original, remaining_cost - penalty))


def net_worth(cash: int, shelf_units: int, cheapest_supplier_price: int,
              live_contract_refunds: Iterable[int]) -> int:
    return cash + shelf_units * cheapest_supplier_price + sum(live_contract_refunds)


# ---------------------------------------------------------------------------
# Decision helpers
# ---------------------------------------------------------------------------

def deliveries_if_no_queue(duration_ticks: int) -> int:
    """A contract submitted between ticks t and t+1 activates at t+1 (if capacity is
    free) and delivers on t+2 .. t+duration: ``duration - 1`` deliveries."""
    return max(0, duration_ticks - 1)


def unit_cost_multiplier(duration_ticks: int, cancel_after: int | None,
                         penalty_percent: int = DEFAULT_CANCEL_PENALTY_PERCENT) -> float:
    """Effective paid-per-delivered-unit multiplier of the listed/offered price.

    ``cancel_after=k`` means cancelling right after the k-th delivery (requires
    ``1 <= k <= duration-2``; the contract must still be ACTIVE).  ``None`` means
    letting it run to expiry (``duration-1`` deliveries when activated immediately).
    Ignores integer floor rounding of the penalty.
    """
    d = duration_ticks
    if cancel_after is None:
        k = deliveries_if_no_queue(d)
        return d / k if k else math.inf
    k = cancel_after
    if not 1 <= k <= d - 2:
        raise ValueError("cancel_after must be in [1, duration-2]")
    keep = 1 - penalty_percent / 100
    paid = d - keep * (d - k)
    return paid / k


def best_price(pool: int, avg_wholesale: float, unit_cost: float, stock_cap: int | None = None,
               k: float = DEFAULT_ELASTICITY_K, lo: int = 1, hi: int | None = None) -> int:
    """Integer price maximizing ``(price - unit_cost) * min(willing(price), stock_cap)``
    for a single zone pool.  Myopic (ignores rating feedback)."""
    if hi is None:
        hi = max(lo, int(k * avg_wholesale))
    best, best_val = lo, -math.inf
    for price in range(lo, hi + 1):
        units = willing_demand(pool, price, avg_wholesale, k)
        if stock_cap is not None:
            units = min(units, stock_cap)
        val = (price - unit_cost) * units
        if val > best_val:
            best, best_val = price, val
    return best
