"""X5 replay mapping: flight-record actions -> engine script (tick alignment, contract ids, auction caps)."""

from __future__ import annotations

from sim.replay_parity import script_of


def _tick(t):
    return {"k": "event", "event": "tick", "data": {"phase": "PLAYING", "tick": t, "leaderboard": []}}


def _post(sup, store, qty, price, dur, status=200):
    return {"k": "action", "method": "POST", "path": "/contracts", "status": status,
            "body": {"supplierId": sup, "storeId": store, "quantityPerTick": qty, "offeredPrice": price,
                     "durationTicks": dur}}


def _contracts(*cs):
    return {"k": "event", "event": "contracts", "data": {"contracts": [
        {"contractId": cid, "supplierId": s, "storeId": st, "quantityPerTick": q, "offeredPrice": p,
         "durationTicks": d, "endTick": e, "status": "QUEUED"} for cid, s, st, q, p, d, e in cs]}}


def test_script_of_maps_ids_ticks_and_auction():
    recs = [
        _tick(1),
        {"k": "action", "method": "PUT", "path": "/stores/5/pricing", "status": 200, "body": {"price": 40}},
        _post(2, 5, 10, 18, 4),             # server stamped tick 1 (endTick 5)
        _post(2, 5, 20, 18, 4),             # sent after tick 1 but stamped tick 2 (endTick 6): late
        _post(2, 5, 30, 18, 4, status=400),  # rejected: not replayed
        _tick(2),
        _contracts((101, 2, 5, 10, 18, 4, 5), (107, 2, 5, 20, 18, 4, 6)),
        {"k": "action", "method": "DELETE", "path": "/contracts/107", "status": 200, "body": None},
    ]
    run = {"names": ["A", "B"], "tindex": {"A": 0, "B": 1}, "recs": {"A": recs, "B": []},
           "auction": {5: ("A", 7, "HIGH_BIDDER"), 6: (None, 0, "NO_BIDS"), 9: ("B", 3, "HIGH_BIDDER")}}
    script, log = script_of(run, "A")
    assert script["bids"] == {"5": 7, "9": 2}                  # A won 5 at 7; on B's store (3) A bids 3 - 1
    assert script["prices"] == [{"tick": 1, "store_id": 5, "price": 40}]
    assert [(o["tick"], o["qty"], o["key"]) for o in script["orders"]] == [(1, 10, 101), (2, 20, 107)]
    assert script["cancels"] == [{"tick": 2, "nth": 1}]
    assert log[-1] == {"late_orders": 1, "unmatched_cancels": 0, "unmatched_orders": 0}
