"""Replay a C++ policy recording through the real Python ``BaselineStrategy`` (M1 parity).

The C++ "record" policy (engine/policies/record.cpp) writes every observation a team received in
an engine game plus the decision the C++ policy made. Here each observation is turned into the
``WorldState`` the live Python bot would hold at that moment, the Python strategy decides through
a fake client, and both decisions are returned side by side.

Mapping sim -> spicebot (documented differences, all equivalent for the decisions):
  * names: team ``T<i>``, store ``S<id>``, zone ``str(id)``; topology is complete (sim maps).
  * auction: one cap per round. SEQUENTIAL -> ``bid_cap``; ZONE_PARALLEL -> ``feed_sniper`` over the
    open batch (nobody leads yet). ``rounds_left`` = rounds still to close incl. the open one.
  * PLAYING: the contract cap is probed at the first tick (as the live bot does at PLAYING start),
    every order is accepted (the Python debits its balance the same way).
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from spicebot.estimate import HorizonBelief
from spicebot.state import AuctionRound, Contract, Store, Supplier, WorldState, Zone
from spicebot.strategy.base import Context, GameSettings
from spicebot.strategy.baseline import BaselineStrategy


class _Rec:
    def note(self, *a: Any, **k: Any) -> None:
        pass


@dataclass
class _FakeClient:
    suppliers_payload: list[dict] = field(default_factory=list)
    prices: dict[int, int] = field(default_factory=dict)
    orders: list[dict] = field(default_factory=list)
    cancels: list[int] = field(default_factory=list)
    base_url: str = "sim://"
    api_key: str = ""

    async def suppliers(self) -> list[dict]:
        return self.suppliers_payload

    async def set_price(self, store_id: int, price: int) -> None:
        self.prices[store_id] = price

    async def cancel_contract(self, cid: int) -> None:
        self.cancels.append(cid)

    async def submit_contract(self, supplier_id: int, store_id: int, qty: int, price: int, duration: int) -> None:
        self.orders.append({"supplier_id": supplier_id, "store_id": store_id, "qty_per_tick": qty,
                            "offered_price": price, "duration": duration})

    def reset(self) -> None:
        self.prices, self.orders, self.cancels = {}, [], []


class _FakeSniper:
    def __init__(self) -> None:
        self.caps: dict[int, int] = {}

    def update(self, round_id: int, ends_at_ms: int, high_bid: int, mine: bool, cap: int, min_bid: int,
               priority: float = 0.0) -> None:
        self.caps[round_id] = cap


def team(i: int) -> str | None:
    return None if i is None or i < 0 else f"T{i}"


class PyBaselineReplay:
    """Feeds one team's recording to a fresh Python BaselineStrategy."""

    def __init__(self, params: dict | None = None, prior_playing_ticks: int = 50):
        self.client = _FakeClient()
        self.state = WorldState()
        self.settings = GameSettings(horizon=HorizonBelief(prior=prior_playing_ticks))
        self.ctx = Context(client=self.client, state=self.state, rec=_Rec(), settings=self.settings,
                           log=logging.getLogger("py_baseline"), params=dict(params or {}))
        self.strat = BaselineStrategy(self.ctx)
        self.map: dict | None = None
        self.probed = False

    # ------------------------------------------------------------ state
    def _load_map(self, m: dict) -> None:
        self.map = m
        s = self.state
        s.team_name = None
        s.stores = {st["id"]: Store(id=st["id"], name=f"S{st['id']}", shelf_capacity=st["shelf_capacity"],
                                    zones={str(z) for z in st["zones"]}) for st in m["stores"]}
        s.zones = {str(z["id"]): Zone(id=z["id"], name=str(z["id"]), population=z["population"],
                                      store_ids={st["id"] for st in m["stores"] if z["id"] in st["zones"]})
                   for z in m["zones"]}
        s.topology_complete = all(st["zones"] for st in m["stores"])
        self.client.suppliers_payload = [{"id": k["id"], "name": f"K{k['id']}", "pricePerUnit": k["price"],
                                          "capacityPerTick": k["capacity"], "usedCapacity": 0}
                                         for k in m["suppliers"]]
        s.apply_suppliers(self.client.suppliers_payload)

    def _owners(self, owners_by_index: list[int]) -> None:
        for i, st in enumerate(self.map["stores"]):
            self.state.stores[st["id"]].owner = team(owners_by_index[i])

    # ------------------------------------------------------------ auction
    def bid(self, r: dict) -> int:
        s = self.state
        s.phase = "AUCTION"
        s.team_name = team(r["my_team"])
        s.balance = r["cash"]
        s.n_teams = r["n_teams"]
        s.auction_settings = {"maxStoresPerTeam": r["max_stores_per_team"]}
        self._owners([w if w >= 0 else -1 for w in r["closed_winner"]])
        n_closed = len(s.stores) - (r["rounds_left"] + 1)
        s.closed_auctions = {-(i + 1): None for i in range(max(0, n_closed))}  # only len() is used
        stores = self.map["stores"]

        def rnd(si: int) -> AuctionRound:
            st = stores[si]
            return AuctionRound(round_id=si + 1, store_name=f"S{st['id']}", shelf_capacity=st["shelf_capacity"],
                                high_bid=0, leader=None, ends_at_ms=0, status="OPEN",
                                zone_names=[str(z) for z in st["zones"]])

        if len(r["open_rounds"]) <= 1:
            s.auctions = {}
            return self.strat.bid_cap(rnd(r["store_index"]))
        s.auctions = {si + 1: rnd(si) for si in r["open_rounds"]}
        sn = _FakeSniper()
        self.strat.sniper = sn
        try:
            self.strat.feed_sniper()
        finally:
            self.strat.sniper = None
        return sn.caps[r["store_index"] + 1]

    # ------------------------------------------------------------ playing
    def tick(self, r: dict) -> dict:
        s, st = self.state, self.settings
        s.phase = "PLAYING"
        s.team_name = team(r["my_team"])
        s.tick = r["tick"]
        s.balance = r["cash"]
        s.n_teams = len(r["team_score"])
        s.leaderboard = [{"teamName": team(i), "score": r["team_score"][i], "totalRevenue": r["team_revenue"][i],
                          "balance": r["team_balance"][i]} for i in range(len(r["team_score"]))]
        self._owners(r["store_owner"])
        mine = {x["store_id"]: x for x in r["my_stores"]}
        for i, m in enumerate(self.map["stores"]):
            sto = s.stores[m["id"]]
            sto.rating = r["store_rating"][i]
            sto.inventory = mine[m["id"]]["inventory"] if m["id"] in mine else 0
            sto.price = mine[m["id"]]["price"] if m["id"] in mine and mine[m["id"]]["price"] >= 0 else None
        for i, k in enumerate(self.client.suppliers_payload):
            k["usedCapacity"] = r["supplier_used"][i]
        s.apply_suppliers(self.client.suppliers_payload)
        s.contracts = {c["id"]: Contract(id=c["id"], supplier_id=c["supplier_id"], store_id=c["store_id"],
                                         qty=c["qty_per_tick"], offered_price=c["offered_price"],
                                         duration=c["duration"],
                                         start_tick=c["start_tick"] if c["active"] else None,
                                         end_tick=c["submitted_tick"] + c["duration"],
                                         status="ACTIVE" if c["active"] else "QUEUED")
                       for c in r["my_contracts"]}
        if not self.probed:  # live bot: contract-cap probe at PLAYING start
            st.max_contract_duration = r["max_contract_duration"]
            st.horizon.set_cap(st.max_contract_duration)
            self.probed = True
        self.client.reset()
        asyncio.run(self.strat.on_tick(r["tick"]))
        return {"prices": sorted(self.client.prices.items()),
                "orders": list(self.client.orders),
                "cancel_ids": list(self.client.cancels),
                "learned": {"dpc": st.econ.demand_per_customer, "k": st.econ.elasticity_k,
                            "penalty_pct": st.econ.cancel_penalty_percent, "plan_T": st.horizon.plan_T()}}


def cpp_action(r: dict) -> dict:
    a = r["action"]
    return {"prices": sorted((p["store_id"], p["price"]) for p in a["prices"]),
            "orders": a["orders"], "cancel_ids": a["cancel_ids"]}


def replay(path: str | Path, params: dict | None = None) -> list[dict]:
    """Every decision of one recorded team: [{type, tick|round, cpp, py}]."""
    rep = PyBaselineReplay(params)
    out = []
    for line in Path(path).read_text().splitlines():
        r = json.loads(line)
        if r["type"] == "map":
            rep._load_map(r)
        elif r["type"] == "auction":
            out.append({"type": "auction", "round": r["round_id"], "cpp": r["cap"], "py": rep.bid(r)})
        elif r["type"] == "tick":
            py = rep.tick(r)
            out.append({"type": "tick", "tick": r["tick"], "cpp": cpp_action(r), "py": py,
                        "explain": r.get("explain", {})})
    return out
