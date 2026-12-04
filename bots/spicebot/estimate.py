"""Online inference of the game settings players cannot read from the API.

The organizers configure them per game and may never announce them (GAME_MANUAL.md: "obtain
other game settings from the organizers"). The bot must therefore learn them while playing.

| Hidden setting                  | Observable used                                                   |
|---------------------------------|-------------------------------------------------------------------|
| demandPerCustomer, elasticity k | own sales per tick (stock before - stock after), cross-checked     |
|                                 | with the team's delta totalRevenue; needs >= 2 distinct prices      |
| contractCancelPenaltyPercent    | score - cash - shelf*min price = sum of live-contract refunds       |
| playingTicks                    | contract-cap probe (N = max(1, min(T, floor(T*f)))) + ticks seen    |

Everything here is pure (no I/O) so it can be unit-tested with synthetic data produced by
:mod:`spicebot.econ`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from spicebot import econ


# ---------------------------------------------------------------------------
# Demand: demandPerCustomer (dpc) and elasticity k
# ---------------------------------------------------------------------------

@dataclass
class SalesObs:
    """One store, one tick of shopping."""
    tick: int
    store_id: int
    price: int
    customers: list[int]  # per served zone, exact (rating split known before the tick)
    sold: int
    censored: bool  # True when the store sold out (willing demand >= sold, not == sold)


def predict_willing(customers: Sequence[int], price: int, dpc: float, k: float, avg_w: float) -> int:
    frac = econ.willing_fraction(price, avg_w, k)
    return sum(econ.java_round(econ.demand_pool(c, dpc) * frac) for c in customers)


@dataclass
class DemandEstimate:
    dpc: float
    k: float
    n_exact: int
    n_prices: int
    rms: float
    confident: bool


class DemandEstimator:
    """Fit (dpc, k) to observed sales.

    Unconstrained observations satisfy ``sold = sum_z round(round(c_z*dpc) * (1 - p/(k*w)))``,
    which is ~linear: ``sold ~= a*C - b*C*p`` with ``a = dpc``, ``b = dpc/(k*w)``. A 2x2
    least-squares solve gives a start point, then a local grid on the exact rounded model
    refines it. Censored observations (sold out) only enforce ``willing >= sold``.
    With a single distinct price, k is not identifiable: dpc is fitted with k at its prior.
    """

    def __init__(self, avg_w: float, prior_dpc: float = econ.DEFAULT_DEMAND_PER_CUSTOMER,
                 prior_k: float = econ.DEFAULT_ELASTICITY_K, max_obs: int = 60):
        self.avg_w = avg_w
        self.prior_dpc = prior_dpc
        self.prior_k = prior_k
        self.max_obs = max_obs
        self.obs: list[SalesObs] = []

    def add(self, o: SalesObs) -> None:
        if o.sold < 0 or sum(o.customers) <= 0:
            return
        self.obs.append(o)
        if len(self.obs) > self.max_obs:
            self.obs = self.obs[-self.max_obs:]

    def _loss(self, dpc: float, k: float) -> float:
        err = 0.0
        for o in self.obs:
            pred = predict_willing(o.customers, o.price, dpc, k, self.avg_w)
            if not o.censored:
                err += (pred - o.sold) ** 2
            elif pred < o.sold:
                err += (o.sold - pred) ** 2
        return err

    def k_bounds(self) -> tuple[float, float]:
        """Hard bounds on k: a sale at price p proves p < k*w; zero sales with stock on the
        shelf (unconstrained) proves p >= k*w (or zero customers, excluded upstream)."""
        w = self.avg_w
        lo = max([o.price / w for o in self.obs if o.sold > 0 and o.price > 0], default=1.0)
        hi = min([o.price / w for o in self.obs if o.sold == 0 and not o.censored and o.price > 0],
                 default=math.inf)
        return lo, hi

    def _clamp_k(self, k: float) -> float:
        lo, hi = self.k_bounds()
        if hi < math.inf and k >= hi:
            k = max(lo * 1.001, (lo + hi) / 2 if lo > 1.0 else hi * 0.85)
        if k <= lo:
            k = lo * 1.05 if hi == math.inf else (lo + min(hi, lo * 1.1)) / 2
        return k

    def estimate(self) -> DemandEstimate:
        exact = [o for o in self.obs if not o.censored and o.price > 0 and o.sold > 0]
        prices = {o.price for o in exact}
        if not exact:
            # Possibly priced above the reservation price: pull k (hence our price) down.
            return DemandEstimate(self.prior_dpc, self._clamp_k(self.prior_k), 0, 0, math.inf, False)
        w = self.avg_w
        if len(prices) >= 2:
            # least squares on y = a*C - b*(C*p)
            s11 = s12 = s22 = t1 = t2 = 0.0
            for o in exact:
                c = sum(o.customers)
                x1, x2 = c, -c * o.price
                s11 += x1 * x1; s12 += x1 * x2; s22 += x2 * x2
                t1 += x1 * o.sold; t2 += x2 * o.sold
            det = s11 * s22 - s12 * s12
            if abs(det) > 1e-9:
                a = (t1 * s22 - t2 * s12) / det
                b = (s11 * t2 - s12 * t1) / det
                dpc0 = a if a > 0 else self.prior_dpc
                k0 = a / (b * w) if b > 0 and a > 0 else self.prior_k
            else:
                dpc0, k0 = self.prior_dpc, self.prior_k
            dpc0 = min(max(dpc0, 0.05), 20.0)
            k0 = min(max(k0, 1.01), 50.0)
            best = (self._loss(dpc0, k0), dpc0, k0)
            for scale in (0.15, 0.04, 0.01):  # coarse-to-fine local grid on the exact model
                _, bd, bk = best
                for i in range(-8, 9):
                    for j in range(-8, 9):
                        d = bd * (1 + scale * i / 8)
                        kk = bk * (1 + scale * j / 8)
                        if d <= 0 or kk <= 1.0:
                            continue
                        l = self._loss(d, kk)
                        if l < best[0]:
                            best = (l, d, kk)
            loss, dpc, k = best
        else:
            # one price: fit dpc only, k at its prior (clamped into the proven bounds)
            k = self._clamp_k(self.prior_k)
            frac = econ.willing_fraction(next(iter(prices)), w, k)
            num = sum(o.sold for o in exact)
            den = sum(sum(o.customers) * frac for o in exact)
            dpc = num / den if den > 0 else self.prior_dpc
            best = (self._loss(dpc, k), dpc)
            for scale in (0.1, 0.02):
                for i in range(-10, 11):
                    d = best[1] * (1 + scale * i / 10)
                    if d > 0:
                        l = self._loss(d, k)
                        if l < best[0]:
                            best = (l, d)
            loss, dpc = best
        rms = math.sqrt(loss / max(1, len(exact)))
        # Rounding alone gives at most ~1 unit of error per served zone.
        confident = len(exact) >= 3 and rms <= 1.5 + 0.5 * max(len(o.customers) for o in exact)
        return DemandEstimate(dpc, k, len(exact), len(prices), rms, confident)


# ---------------------------------------------------------------------------
# Cancellation penalty
# ---------------------------------------------------------------------------

@dataclass
class LiveContract:
    offered_price: int
    qty: int
    duration: int
    end_tick: int
    start_tick: int | None


def infer_penalty_percent(score: int, cash: int, shelf_units: int, min_supplier_price: int,
                          contracts: Sequence[LiveContract], current_tick: int) -> int | None:
    """Solve ``score = cash + shelf*min_price + sum refund(pi)`` for the integer penalty pi.

    Returns None when there is no live contract or no (unique) exact solution.
    """
    if not contracts:
        return None
    target = score - cash - shelf_units * min_supplier_price
    hits = []
    for pi in range(0, 101):
        total = sum(econ.contract_refund(c.offered_price, c.qty, c.duration, c.end_tick, c.start_tick,
                                         current_tick, pi) for c in contracts)
        if total == target:
            hits.append(pi)
    if not hits:
        return None
    if len(hits) > 1 and max(hits) - min(hits) > 1:
        return None  # ambiguous (e.g. every refund is 0)
    return hits[0]


# ---------------------------------------------------------------------------
# Game length
# ---------------------------------------------------------------------------

@dataclass
class HorizonBelief:
    """Belief over playingTicks T.

    * exact: announced by the organizers (CLI) -> used as is.
    * cap N from the probe and an assumed contract fraction f: ``N = max(1, min(T, floor(T*f)))``
      gives ``T in [N/f, (N+1)/f)``; if N == 1, only ``T < 2/f``.
    * every observed tick t proves ``T >= t`` (the game is not finished yet).
    Planning value: the range's lower bound (round-number prior) until the game outlives it, then a
    high quantile of the remaining range (running dry costs ~the full margin per tick, while supply
    bought past the end keeps (1 - penalty) of its value).
    """
    exact: int | None = None
    prior: int = 50
    fraction: float = 0.1
    cap: int | None = None
    min_seen: int = 0
    quantile: float = 0.8
    bounds: tuple[int, int] | None = field(default=None)

    def set_cap(self, cap: int) -> None:
        self.cap = cap
        f = self.fraction
        if cap <= 1:
            self.bounds = (1, max(1, math.ceil(2 / f) - 1))
        else:
            self.bounds = (math.ceil(cap / f), math.ceil((cap + 1) / f) - 1)

    def observe_tick(self, tick: int) -> None:
        self.min_seen = max(self.min_seen, tick)

    def plan_T(self) -> int:
        if self.exact:
            return self.exact
        if self.bounds is None:
            return max(self.prior, self.min_seen + 1)
        lo, hi = self.bounds
        if self.min_seen > hi:
            # The game outlived the range => the assumed fraction f is wrong. Fall back to an
            # unknown-horizon rule (geometric growth) instead of "ending" every few ticks.
            return max(self.prior, int(1.5 * self.min_seen) + 5)
        if self.min_seen < lo:
            # Organizers type round numbers (50, 100, 1800): with f = 0.1 the lower bound N/f is
            # exactly that number. Verified live: cap 7 -> T = 70, while the 80% quantile said 77.
            return lo
        # The game outlived the round-number guess: spread over what is left of the range.
        rest_lo = self.min_seen + 1
        return max(rest_lo, int(round(rest_lo + self.quantile * (hi - rest_lo))))

    def is_exact(self) -> bool:
        return bool(self.exact)


def revenue_consistent(observed_delta: int, predicted: Iterable[tuple[int, int]]) -> bool:
    """Cross-check: team delta totalRevenue == sum(price * sold) over our stores."""
    return observed_delta == sum(p * q for p, q in predicted if p > 0)
