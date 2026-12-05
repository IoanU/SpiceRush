"""World model assembled from REST reads and SSE events.

Where each fact comes from (see docs/research/GAME_MECHANICS_VERIFIED.md):
  * phase, tick, auctionSettings, stores (id/name/rating/owner), zones (id/name/pop): GET /game/state
  * shelfCapacity: GET /stores/{id} (also in `auction` and `market` events)
  * store -> zones membership: zones[].storeIds in GET /game/state (organizers' API, 2026-12-04);
    older servers: GET /game/map (only for uploaded maps with geometry),
    otherwise `auction` events (zoneNames of the store on sale) and `zone-stats`
    events (every PLAYING tick).  NOT available via REST for the Default map.
  * suppliers (price, capacity, usedCapacity of ACTIVE contracts): GET /suppliers
  * my contracts: ONLY via the `contracts` SSE event (there is no GET /contracts)
  * my stores' inventory/rating: `market` SSE event each tick
  * leaderboard (score, balance, revenue of every team): `tick` event
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Store:
    id: int
    name: str
    rating: float = 3.0
    owner: str | None = None
    shelf_capacity: int | None = None
    zones: set[str] = field(default_factory=set)  # zone names
    inventory: int = 0  # only known for my stores (or with public visibility)
    price: int | None = None  # my last confirmed price


@dataclass
class Zone:
    id: int | None
    name: str
    population: int
    store_ids: set[int] = field(default_factory=set)


@dataclass
class Supplier:
    id: int
    name: str
    price: int
    capacity: int
    used: int = 0
    queued: int | None = None

    @property
    def free(self) -> int:
        return self.capacity - self.used


@dataclass
class Contract:
    id: int
    supplier_id: int
    store_id: int
    qty: int
    offered_price: int
    duration: int
    start_tick: int | None
    end_tick: int
    status: str

    @staticmethod
    def from_event(d: dict) -> "Contract":
        return Contract(id=int(d["contractId"]), supplier_id=int(d["supplierId"]), store_id=int(d["storeId"]),
                        qty=int(d["quantityPerTick"]), offered_price=int(d["offeredPrice"]),
                        duration=int(d["durationTicks"]),
                        start_tick=None if d.get("startTick") is None else int(d["startTick"]),
                        end_tick=int(d["endTick"]), status=str(d["status"]))


@dataclass
class AuctionRound:
    round_id: int
    store_name: str
    shelf_capacity: int
    high_bid: int
    leader: str | None
    ends_at_ms: int
    status: str
    zone_names: list[str]
    win_outcome: str | None = None


@dataclass
class WorldState:
    team_name: str | None = None
    phase: str = "UNKNOWN"
    tick: int = 0
    balance: int = 0
    auction_settings: dict[str, Any] = field(default_factory=dict)
    stores: dict[int, Store] = field(default_factory=dict)
    zones: dict[str, Zone] = field(default_factory=dict)
    suppliers: dict[int, Supplier] = field(default_factory=dict)
    contracts: dict[int, Contract] = field(default_factory=dict)  # live (QUEUED/ACTIVE)
    terminal_contract_ids: set[int] = field(default_factory=set)
    auctions: dict[int, AuctionRound] = field(default_factory=dict)
    closed_auctions: dict[int, AuctionRound] = field(default_factory=dict)
    leaderboard: list[dict] = field(default_factory=list)
    topology_complete: bool = False  # True once store->zone membership is fully known
    n_teams: int = 0  # player teams (lobby roster in LOBBY, leaderboard size in PLAYING)
    last_event_recv_ms: float = 0.0  # local wall-clock receipt time of the event being handled

    # ------------------------------------------------------------- helpers
    def store_by_name(self, name: str) -> Store | None:
        for s in self.stores.values():
            if s.name == name:
                return s
        return None

    def my_stores(self) -> list[Store]:
        return [s for s in self.stores.values() if self.team_name and s.owner == self.team_name]

    def live_contracts_for(self, store_id: int) -> list[Contract]:
        return [c for c in self.contracts.values() if c.store_id == store_id]

    def supplier_prices(self) -> list[int]:
        return [s.price for s in self.suppliers.values()]

    def my_score(self) -> int | None:
        for e in self.leaderboard:
            if e.get("teamName") == self.team_name:
                return int(e["score"])
        return None

    # -------------------------------------------------------------- REST
    def apply_game_state(self, gs: dict) -> None:
        self.phase = str(gs.get("phase", self.phase))
        self.tick = int(gs.get("tick", self.tick))
        self.auction_settings = gs.get("auctionSettings") or self.auction_settings
        if gs.get("lobbyTeams"):
            # NOTE: lists every registered player team, which may exceed the game roster.
            self.n_teams = len(gs["lobbyTeams"])
        seen = set()
        for s in gs.get("stores") or []:
            if not s.get("id"):  # defensive: never invent a store from an entry without id
                continue
            sid = int(s["id"])
            seen.add(sid)
            st = self.stores.get(sid) or Store(id=sid, name=s["name"])
            st.name = s["name"]
            st.rating = float(s.get("rating") or st.rating)
            st.owner = s.get("owner")
            self.stores[sid] = st
        for sid in list(self.stores):
            if sid not in seen:  # map changed (game reset / new game)
                del self.stores[sid]
        zones = {}
        for z in gs.get("zones") or []:
            old = self.zones.get(z["name"])
            zones[z["name"]] = Zone(id=int(z["id"]), name=z["name"], population=int(z["population"]),
                                    store_ids=old.store_ids if old else set())
        if zones:
            self.zones = zones
            # zones[].storeIds (organizers' API change 2026-12-04): full store->zone topology from the first
            # GET /game/state; older servers omit it and the event-based path below still applies
            raw = gs.get("zones") or []
            if any(isinstance(z.get("storeIds"), list) for z in raw):
                for st in self.stores.values():
                    st.zones = set()
                for z in raw:
                    for sid in z.get("storeIds") or []:
                        if isinstance(sid, int) and sid > 0 and sid in self.stores:
                            self.stores[sid].zones.add(z["name"])
                self._rebuild_zone_membership()
                self.topology_complete = bool(self.stores) and all(s.zones for s in self.stores.values())

    def apply_store_detail(self, d: dict) -> None:
        sid = int(d["id"])
        st = self.stores.get(sid) or Store(id=sid, name=d["name"])
        st.shelf_capacity = int(d["shelfCapacity"])
        st.rating = float(d.get("rating") or st.rating)
        st.owner = d.get("owner")
        inv = d.get("inventory")
        if inv is not None:
            st.inventory = sum(int(i["quantity"]) for i in inv)
        for p in d.get("pricing") or []:
            st.price = int(p["price"])
        self.stores[sid] = st

    def apply_suppliers(self, lst: list[dict]) -> None:
        self.suppliers = {int(s["id"]): Supplier(
            id=int(s["id"]), name=s["name"], price=int(s["pricePerUnit"]),
            capacity=int(s["capacityPerTick"]), used=int(s.get("usedCapacity") or 0),
            queued=None if s.get("queuedQuantity") is None else int(s["queuedQuantity"]))
            for s in lst}

    def apply_map(self, m: dict) -> None:
        """GET /game/map: uploaded maps with geometry expose store zones + capacity."""
        data = (m or {}).get("data")
        if not data:
            return
        by_name = {s.name: s for s in self.stores.values()}
        for gs in data.get("stores") or []:
            st = by_name.get(gs.get("name"))
            if st is None:
                continue
            if gs.get("shelfCapacity") is not None:
                st.shelf_capacity = int(gs["shelfCapacity"])
            st.zones = set(gs.get("zones") or [])
        self._rebuild_zone_membership()
        self.topology_complete = all(s.zones for s in self.stores.values())

    def _rebuild_zone_membership(self) -> None:
        for z in self.zones.values():
            z.store_ids = set()
        for s in self.stores.values():
            for zn in s.zones:
                if zn in self.zones:
                    self.zones[zn].store_ids.add(s.id)

    # --------------------------------------------------------------- SSE
    def apply_event(self, name: str, d: Any) -> None:
        if name == "tick":
            self.tick = int(d["tick"])
            self.phase = str(d["phase"])
            self.leaderboard = d.get("leaderboard") or []
            if self.leaderboard:
                self.n_teams = len(self.leaderboard)  # exact roster (participants only)
            for e in self.leaderboard:
                if e.get("teamName") == self.team_name:
                    self.balance = int(e["balance"])
        elif name == "market":
            for s in d.get("stores") or []:
                if not s.get("storeId"):  # {} entries (see zone-stats)
                    continue
                sid = int(s["storeId"])
                st = self.stores.get(sid) or Store(id=sid, name=s["storeName"])
                st.rating = float(s["rating"])
                st.shelf_capacity = int(s["shelfCapacity"])
                st.inventory = int(s["usedShelfSpace"])
                if self.team_name:
                    st.owner = self.team_name
                self.stores[sid] = st
        elif name == "contracts":
            live = {}
            for c in d.get("contracts") or []:
                ct = Contract.from_event(c)
                live[ct.id] = ct
            self.contracts = live
            for cid in (d.get("expired") or []) + (d.get("cancelled") or []):
                self.terminal_contract_ids.add(int(cid))
                self.contracts.pop(int(cid), None)
        elif name == "auction":
            r = AuctionRound(round_id=int(d["roundId"]), store_name=d["storeName"],
                             shelf_capacity=int(d["shelfCapacity"]), high_bid=int(d["currentHighBid"]),
                             leader=d.get("currentLeader"), ends_at_ms=int(d["endsAtEpochMs"]),
                             status=d["status"], zone_names=list(d.get("zoneNames") or []),
                             win_outcome=d.get("winOutcome"))
            st = self.store_by_name(r.store_name)
            if st is not None:
                st.shelf_capacity = r.shelf_capacity
                if r.zone_names:
                    st.zones = set(r.zone_names)
                    self._rebuild_zone_membership()
            if r.status == "OPEN":
                self.auctions[r.round_id] = r
            else:
                self.auctions.pop(r.round_id, None)
                self.closed_auctions[r.round_id] = r
        elif name == "zone-stats":
            for z in d.get("zones") or []:
                zone = self.zones.get(z["zoneName"]) or Zone(id=int(z["zoneId"]), name=z["zoneName"],
                                                             population=int(z["population"]))
                zone.id = int(z["zoneId"])
                zone.population = int(z["population"])
                zone.store_ids = set()
                for s in z.get("stores") or []:
                    if not s.get("storeId"):  # defensive: skip entries without a storeId
                        continue
                    sid = int(s["storeId"])
                    st = self.stores.get(sid) or Store(id=sid, name=s["storeName"])
                    st.rating = float(s["rating"])
                    st.owner = s.get("ownerTeam")
                    st.zones.add(zone.name)
                    self.stores[sid] = st
                    zone.store_ids.add(sid)
                self.zones[zone.name] = zone
            for st in self.stores.values():  # stores sent as {}: membership from their auction zoneNames
                for zn in st.zones:
                    if zn in self.zones:
                        self.zones[zn].store_ids.add(st.id)
            self.topology_complete = True
