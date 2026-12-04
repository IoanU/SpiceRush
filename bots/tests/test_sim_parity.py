"""Parity oracle (X1): the C++ engine (through the C ABI) must equal spicebot.econ exactly.

Kernel-level checks (refund, allocation, shopping + ratings on random scenarios) and one
game-level replay: scripted teams play a small multi-zone map in the engine, and the same
script is replayed here tick by tick with econ's formulas (deliveries, queue, expiry, shop,
re-rate, net worth).
"""

from __future__ import annotations

import random

import pytest

from sim import engine
from spicebot import econ

pytestmark = pytest.mark.skipif(
    not engine.lib_path().exists() or engine.abi_version() < 2,
    reason="C++ engine (ABI >= 2) not built: cmake -S engine -B engine/build && cmake --build engine/build",
)


def test_refund_parity():
    rng = random.Random(1)
    cases = [(50, 10, 5, 15, 11, 13), (50, 10, 5, 15, None, 12), (50, 10, 5, 15, None, 15),
             (10, 10, 10, 20, None, 3), (10, 10, 10, 20, 5, 10), (333, 3, 1, 10, None, 1)]
    for _ in range(300):
        dur = rng.randint(1, 12)
        sub = rng.randint(0, 40)
        start = rng.choice([None, sub + rng.randint(1, 4)])
        cases.append((rng.randint(1, 999), rng.randint(1, 500), dur, sub + dur, start, sub + rng.randint(0, 15)))
    for price, qty, dur, end, start, cur in cases:
        pct = rng.choice([0, 7, 20, 35, 50])
        got = engine.eval_kernel({"op": "refund", "offered_price": price, "qty": qty, "duration": dur,
                                  "end_tick": end, "start_tick": start, "current_tick": cur,
                                  "penalty_pct": pct})["refund"]
        assert got == econ.contract_refund(price, qty, dur, end, start, cur, pct)
    assert engine.eval_kernel({"op": "refund", "offered_price": 50, "qty": 10, "duration": 5, "end_tick": 15,
                               "start_tick": 11, "current_tick": 13})["refund"] == 1200


def test_allocation_and_duration_parity():
    assert engine.eval_kernel({"op": "allocate", "stock": 7, "demand": [40, 60]})["allocated"] == [3, 4]
    rng = random.Random(2)
    for _ in range(500):
        demand = [rng.randint(0, 120) for _ in range(rng.randint(1, 4))]
        stock = rng.randint(0, 400)
        got = engine.eval_kernel({"op": "allocate", "stock": stock, "demand": demand})["allocated"]
        assert got == econ.allocate_stock(stock, demand)
    for ticks in (1, 5, 9, 10, 50, 99, 1800):
        for frac in (0.05, 0.1, 0.33, 1.0):
            got = engine.eval_kernel({"op": "max_duration", "playing_ticks": ticks, "fraction": frac})
            assert got["max_duration"] == econ.max_contract_duration(ticks, frac)


def _shop_both(zones, stores, avg, settings=None):
    """Run one shop+re-rate step in C++ and in econ; return (cpp, py) per store id."""
    req = {"op": "shop", "avg_wholesale": avg, "settings": settings or {},
           "zones": [{"id": z, "population": p} for z, p in zones],
           "stores": [{"id": s["id"], "zones": s["zones"], "owned": s["owned"], "rating": s["rating"],
                       "price": s["price"], "stock": s["stock"]} for s in stores]}
    cpp = {r["store_id"]: r for r in engine.eval_kernel(req)["stores"]}
    p = econ.EconParams(**{k: v for k, v in (settings or {}).items()})
    py = econ.shop_tick([econ.ShopZone(z, pop) for z, pop in zones],
                        [econ.ShopStore(s["id"], s["rating"], s["price"], s["stock"], list(s["zones"]), s["owned"])
                         for s in stores], avg, p)
    return cpp, py


def _assert_same(cpp, py):
    for sid, c in cpp.items():
        if sid not in py:
            assert not c["shopped"], sid
            continue
        r = py[sid]
        assert c["shopped"]
        key = lambda d: {int(k): v for k, v in d.items()}  # noqa: E731
        assert key(c["customers"]) == r.customers
        assert key(c["pool"]) == r.pool
        assert key(c["willing"]) == r.willing
        assert key(c["sold"]) == r.sold
        assert c["revenue"] == r.revenue
        assert c["stock_after"] == r.stock_after
        assert c["new_rating"] == r.new_rating  # bit-exact


def test_rating_worked_example_parity():
    stores = [dict(id=1, zones=[1], owned=True, rating=3.0, price=20, stock=80),
              dict(id=2, zones=[1], owned=True, rating=3.0, price=40, stock=50)]
    cpp, py = _shop_both([(1, 200)], stores, 20.0)
    _assert_same(cpp, py)
    assert cpp[1]["new_rating"] == pytest.approx(3.013889, abs=1e-6)
    assert cpp[2]["new_rating"] == pytest.approx(2.981778, abs=1e-6)


def test_shop_random_parity():
    rng = random.Random(3)
    for _ in range(400):
        nz = rng.randint(1, 4)
        zone_ids = rng.sample(range(1, 20), nz)
        zones = [(z, rng.randint(0, 600)) for z in zone_ids]
        stores = []
        for sid in range(1, rng.randint(2, 7) + 1):
            zs = sorted(rng.sample(zone_ids, rng.randint(1, min(3, nz))))
            stores.append(dict(id=sid, zones=zs, owned=rng.random() < 0.85,
                               rating=rng.choice([3.0, round(rng.uniform(0.5, 5.0), rng.randint(1, 12))]),
                               price=rng.choice([0, rng.randint(1, 80), rng.randint(15, 40)]),
                               stock=rng.choice([0, rng.randint(0, 50), rng.randint(0, 600)])))
        settings = rng.choice([None, {"demand_per_customer": 1.7, "elasticity_k": 2.5,
                                      "rating_delta_scale": 0.08}])
        cpp, py = _shop_both(zones, stores, rng.choice([20.0, 21.857142857142858, 19.5]), settings)
        _assert_same(cpp, py)


# ----------------------------------------------------------------------------- game-level replay
MAP = {
    "zones": [{"id": 1, "population": 300}, {"id": 2, "population": 220}],
    "stores": [{"id": 1, "shelf_capacity": 120, "zones": [1]},
               {"id": 2, "shelf_capacity": 200, "zones": [1, 2]},
               {"id": 3, "shelf_capacity": 90, "zones": [2]}],
    "suppliers": [{"id": 1, "price": 18, "capacity": 60}, {"id": 2, "price": 23, "capacity": 100}],
}
SETTINGS = {"playing_ticks": 30, "max_contract_fraction": 0.2}


def _scripts():
    a = {"bids": {"1": 900},
         "prices": [{"tick": 0, "store_id": 1, "price": 31}, {"tick": 12, "store_id": 1, "price": 26}],
         "orders": [{"tick": t, "supplier_id": 1, "store_id": 1, "qty": 40, "price": 19, "duration": 6}
                    for t in range(0, 26, 5)],
         "cancels": [{"tick": 9, "nth": 1}]}
    b = {"bids": {"2": 1200},
         "prices": [{"tick": 0, "store_id": 2, "price": 38}, {"tick": 7, "store_id": 2, "price": 22}],
         "orders": [{"tick": t, "supplier_id": 1, "store_id": 2, "qty": 30, "price": 21, "duration": 4}
                    for t in range(0, 28, 3)]
         + [{"tick": 2, "supplier_id": 2, "store_id": 2, "qty": 90, "price": 23, "duration": 6},
            {"tick": 14, "supplier_id": 2, "store_id": 2, "qty": 50, "price": 30, "duration": 1}]}
    c = {"bids": {"3": 700}, "prices": [{"tick": 3, "store_id": 3, "price": 45}],
         "orders": [{"tick": 1, "supplier_id": 2, "store_id": 3, "qty": 60, "price": 24, "duration": 6},
                    {"tick": 10, "supplier_id": 2, "store_id": 3, "qty": 30, "price": 25, "duration": 6}],
         "cancels": [{"tick": 4, "nth": 0}]}
    return [a, b, c]


def _replay(scripts, owners, paid, settings):
    """Python re-implementation of the tick loop on top of econ (mirrors the manual)."""
    ticks, penalty = settings["playing_ticks"], 20
    maxdur = econ.max_contract_duration(ticks, settings["max_contract_fraction"])
    sup = {s["id"]: s for s in MAP["suppliers"]}
    shelf = {s["id"]: s["shelf_capacity"] for s in MAP["stores"]}
    avg = econ.average_wholesale(s["price"] for s in MAP["suppliers"])
    unit = econ.inventory_unit_value(s["price"] for s in MAP["suppliers"])
    cash = [100_000 - p for p in paid]
    price = {s["id"]: None for s in MAP["stores"]}
    stock = {s["id"]: 0 for s in MAP["stores"]}
    rating = {s["id"]: 3.0 for s in MAP["stores"]}
    used = {k: 0 for k in sup}
    contracts, mine = [], [[] for _ in scripts]
    rows = {}

    def value(c, tick):
        return econ.contract_refund(c["price"], c["qty"], c["dur"], c["end"], c["start"], tick, penalty)

    def decide(tick):
        for team, sc in enumerate(scripts):
            for p in sc.get("prices", []):
                if p["tick"] == tick and owners.get(p["store_id"]) == team:
                    price[p["store_id"]] = p["price"]
            for cn in sc.get("cancels", []):
                if cn["tick"] == tick and cn["nth"] < len(mine[team]):
                    c = mine[team][cn["nth"]]
                    if c["status"] in ("Q", "A"):
                        cash[team] += value(c, tick)
                        if c["status"] == "A":
                            used[c["sup"]] -= c["qty"]
                        c["status"] = "C"
            for o in sc.get("orders", []):
                cost = o["price"] * o["qty"] * o["duration"]
                if o["tick"] != tick or owners.get(o["store_id"]) != team or o["duration"] > maxdur \
                        or cost > cash[team]:
                    continue
                cash[team] -= cost
                c = dict(team=team, sup=o["supplier_id"], store=o["store_id"], qty=o["qty"], price=o["price"],
                         dur=o["duration"], start=None, end=tick + o["duration"], status="Q")
                contracts.append(c)
                mine[team].append(c)

    decide(0)
    for tick in range(1, ticks + 1):
        active_at_start = [c for c in contracts if c["status"] == "A"]
        for c in active_at_start:
            stock[c["store"]] += max(0, min(c["qty"], shelf[c["store"]] - stock[c["store"]]))
        queued = [c for c in contracts if c["status"] == "Q"]
        for c in queued:
            if tick >= c["end"]:
                c["status"] = "E"
        for c in sorted((c for c in queued if c["status"] == "Q"), key=lambda c: -c["price"]):
            if sup[c["sup"]]["capacity"] - used[c["sup"]] >= c["qty"]:
                c["status"], c["start"] = "A", tick
                used[c["sup"]] += c["qty"]
        for c in active_at_start:
            if c["status"] == "A" and tick >= c["end"]:
                c["status"] = "E"
                used[c["sup"]] -= c["qty"]
        res = econ.shop_tick([econ.ShopZone(z["id"], z["population"]) for z in MAP["zones"]],
                             [econ.ShopStore(s["id"], rating[s["id"]], price[s["id"]] or 0, stock[s["id"]],
                                             list(s["zones"]), s["id"] in owners) for s in MAP["stores"]], avg)
        for sid, r in res.items():
            rows[(tick, sid)] = (stock[sid], r.total_sold, r.total_willing, rating[sid], r.new_rating)
            cash[owners[sid]] += r.revenue
            stock[sid], rating[sid] = r.stock_after, r.new_rating
        if tick < ticks:
            decide(tick)
    scores = []
    for team in range(len(scripts)):
        shelf_units = sum(stock[s] for s, t in owners.items() if t == team)
        live = [value(c, ticks) for c in contracts if c["team"] == team and c["status"] in ("Q", "A")]
        scores.append(econ.net_worth(cash[team], shelf_units, unit, live))
    return scores, rows


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_game_replay_parity(seed):
    scripts = _scripts()
    res = engine.run_one({"map": MAP, "settings": SETTINGS, "seed": seed, "trace": True,
                          "policies": [{"name": "script", "params": s} for s in scripts]})
    owners = {a["store_id"]: a["winner"] for a in res["auction"] if a["winner"] >= 0}
    assert owners == {1: 0, 2: 1, 3: 2}
    paid = [0, 0, 0]
    for a in res["auction"]:
        if a["winner"] >= 0:
            paid[a["winner"]] += a["price"]
    scores, rows = _replay(scripts, owners, paid, SETTINGS)
    got = {(t["tick"], t["store_id"]): (t["stock_before"], t["sold"], t["willing"], t["rating_before"],
                                        t["rating_after"]) for t in res["ticks"]}
    assert got == rows
    assert sum(r[1] for r in rows.values()) > 0  # the scenario actually trades
    assert res["scores"] == scores


def test_run_one_default_map_smoke():
    cfg = {"map": "default", "policies": ["fixed"] * 4, "seed": 5}
    a, b = engine.run_one(cfg), engine.run_one(cfg)
    assert a == b
    assert len(a["scores"]) == 4 and len(a["store_ids"]) == 24
    for won, score in zip(a["stores_won"], a["scores"]):
        if won:
            assert score > 0
    m = engine.eval_kernel({"op": "default_map"})
    assert len(m["zones"]) == 8 and len(m["stores"]) == 24
    assert sum(s["capacity"] for s in m["suppliers"]) == 5027
