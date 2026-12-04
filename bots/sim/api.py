"""Python-side dataset/analysis schema (team/PLAN.md §4) — NOT a 1:1 mirror of
engine/include/spice/api.hpp: C++ uses team/store indices, this file uses names/ids and
bots/sim/load.py converts. Policies are C++ only (ADR-1); the `Policy` Protocol below is only for
Python prototypes/tests.

X owns the implementation behind this file (bots/sim/**); MATEI codes against it from minute one.
Change a signature here ONLY by announcing it in team/status/<you>.md first; additive changes
(new optional fields with defaults) are always allowed.

Everything is plain dataclasses so specs/traces pickle across multiprocessing workers and
serialize to parquet rows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


# ----------------------------------------------------------------------------- map + settings
@dataclass(frozen=True)
class StoreSpec:
    id: int
    name: str
    shelf_capacity: int
    zones: tuple[int, ...]  # zone ids this store serves (multi-zone = shared shelf)


@dataclass(frozen=True)
class ZoneSpec:
    id: int
    name: str
    population: int


@dataclass(frozen=True)
class SupplierSpec:
    id: int
    price: int  # listed pricePerUnit
    capacity: int  # capacityPerTick


@dataclass(frozen=True)
class MapSpec:
    name: str
    zones: tuple[ZoneSpec, ...]
    stores: tuple[StoreSpec, ...]
    suppliers: tuple[SupplierSpec, ...]
    seed: int | None = None  # generator seed (None = real/hand-made map)


@dataclass(frozen=True)
class GameSettings:
    """Hidden-to-players settings; Monte Carlo samples these from priors (sim.priors)."""
    playing_ticks: int = 50
    n_teams: int = 8
    starting_cash: int = 100_000
    max_stores_per_team: int = 2
    auction_strategy: str = "SEQUENTIAL"  # or ZONE_PARALLEL
    demand_per_customer: float = 1.5
    elasticity_k: float = 3.0
    cancel_penalty_pct: int = 20
    initial_rating: float = 3.0
    max_contract_fraction: float = 0.1
    fulfillment_target: float = 0.8
    reward_scale: float = 0.02
    penalty_scale: float = 0.05
    rating_delta_scale: float = 0.05
    rating_floor: float = 0.5
    rating_ceiling: float = 5.0


# ----------------------------------------------------------------------------- observations / actions
@dataclass
class StoreObs:
    store_id: int
    rating: float
    inventory: int
    shelf_capacity: int
    price: int | None
    zones: tuple[int, ...]


@dataclass
class TickObs:
    """What a bot legitimately sees after tick `tick` (no hidden settings!)."""
    tick: int
    cash: int
    my_stores: list[StoreObs]
    zone_pop: dict[int, int]
    store_owner: dict[int, str | None]  # all stores (zone-stats)
    store_rating: dict[int, float]  # all stores (zone-stats)
    suppliers: list[SupplierSpec]
    supplier_used: dict[int, int]  # usedCapacity (ACTIVE only)
    my_contracts: list[dict]  # same shape as the `contracts` SSE items
    leaderboard: list[dict]  # teamName, score, balance, totalRevenue
    max_contract_duration: int


@dataclass
class Order:
    supplier_id: int
    store_id: int
    qty_per_tick: int
    offered_price: int
    duration: int


@dataclass
class TickAction:
    prices: dict[int, int] = field(default_factory=dict)  # store_id -> price (only changes)
    orders: list[Order] = field(default_factory=list)
    cancel_ids: list[int] = field(default_factory=list)


@dataclass
class AuctionObs:
    round_id: int
    store: StoreSpec
    high_bid: int
    leader: str | None
    cash: int
    owned: int  # stores already won
    rounds_left: int
    open_rounds: list[int]  # ZONE_PARALLEL batch
    history: list[dict]  # closed rounds so far: store_id, price, winner


class Policy(Protocol):
    """One team's decision maker inside the simulator (sim.adapters wraps BaselineStrategy)."""
    name: str

    def bid_cap(self, obs: AuctionObs) -> int: ...  # max total price we'd pay for this store (0 = skip)

    def on_tick(self, obs: TickObs) -> TickAction: ...


# ----------------------------------------------------------------------------- results (dataset rows)
@dataclass
class StoreTickRow:
    game_id: str
    tick: int
    team: str
    store_id: int
    price: int
    customers: int
    willing: int
    sold: int
    stock_before: int
    rating_before: float
    rating_after: float


@dataclass
class AuctionRow:
    game_id: str
    store_id: int
    winner: str | None
    price: int
    order: int  # auction order index
    features: dict  # static store features at auction time (sim.features.store_features)


@dataclass
class GameResult:
    game_id: str
    map_seed: int | None
    settings: GameSettings
    policies: dict[str, str]  # team -> policy name / param hash
    scores: dict[str, int]  # final net worth
    stores_won: dict[str, list[int]]
    store_value: dict[int, int] = field(default_factory=dict)  # realized profit per store (revenue - goods)
    auction_rows: list[AuctionRow] = field(default_factory=list)
    tick_rows: list[StoreTickRow] = field(default_factory=list)  # optional (trace=True)


# Functions X implements (signatures fixed; stubs raise NotImplementedError until landed):
#   sim.mapgen.generate(seed: int, **cfg) -> MapSpec                     (Las Vegas: always valid)
#   sim.mapgen.default_map() -> MapSpec                                  (server's Default map)
#   sim.priors.sample_settings(rng) -> GameSettings                     (Monte Carlo prior)
#   sim.engine.run_game(map, settings, policies: dict[str, Policy], seed, trace=False) -> GameResult
#   sim.runner.run_many(n, out_dir, workers, policy_factory, ...) -> parquet shards
