"""X5 — real-server parity: replay a recorded arena match in the C++ engine and diff tick by tick.

    uv run python -m sim.replay_parity ../runs/<run>            # prints the report, writes parity.json

Input = one arena.match run directory (results.json + <Team>/bot-*.jsonl flight records of every seat).
Each team becomes an engine "script" policy (engine/src/script_policy.hpp):
  * auction: the real winner bids exactly the price it paid, every other team bids price - 1, so the
    engine's sealed auction (winner pays min(cap, 2nd cap + 1)) reproduces winners and prices exactly;
  * playing: every successful PUT /stores/<id>/pricing, POST /contracts, DELETE /contracts/<id> is replayed
    at the tick of the last `tick` event the bot had seen when it sent the request (= engine decide(tick)).
    Contract ids are mapped to "this team's n-th accepted contract".
Then the engine (trace on) is compared with what the server streamed: leaderboard (cash, score, revenue)
for every team after every tick, and rating + stock of every owned store after every tick.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

from sim import engine


def _jsonl(path: Path) -> list[dict]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass  # a torn last line of a killed bot
    return out


def settings_of(game: dict) -> dict:
    """Server GameDetails -> engine GameSettings fields."""
    return {
        "playing_ticks": game["playingTicks"],
        "starting_cash": game["startingBalance"],
        "max_stores_per_team": game["auctionMaxStoresPerTeam"],
        "demand_per_customer": game["demandPerCustomer"],
        "elasticity_k": game["demandElasticityK"],
        "cancel_penalty_pct": game["contractCancelPenaltyPercent"],
        "initial_rating": game["initialRating"],
        "max_contract_fraction": game["maxContractDurationFraction"],
        "fulfillment_target": game["fulfillmentTarget"],
        "reward_scale": game["fulfillmentRewardScale"],
        "penalty_scale": game["stockoutPenaltyScale"],
        "rating_delta_scale": game["ratingDeltaScale"],
        "rating_floor": game["minRating"],
        "rating_ceiling": game["maxRating"],
        "min_bid": game["auctionMinBid"],
        "max_bid": game["auctionMaxBid"],
        "auction": "SEQUENTIAL",
    }


def load_run(run: Path) -> dict:
    res = json.loads((run / "results.json").read_text(encoding="utf-8"))
    game = res["game"]
    teams = sorted(game["participatingTeams"], key=lambda t: t["teamId"])
    names = [t["name"] for t in teams]
    tindex = {n: i for i, n in enumerate(names)}
    store_by_name = {s["storeName"]: s["storeId"] for s in res["stores"]}
    owner = {s["storeId"]: s["ownerTeamName"] for s in res["stores"]}
    recs = {}
    for name in names:
        files = sorted((run / name.replace(" ", "_")).glob("bot-*.jsonl"))
        recs[name] = [r for f in files for r in _jsonl(f)]
    # auction outcome: CLOSED round events (all seats see all rounds; take the union)
    auction: dict[int, tuple[str | None, int, str | None]] = {}
    round_of: dict[int, int] = {}
    for name in names:
        for r in recs[name]:
            if r.get("k") == "event" and r.get("event") == "auction" and r["data"].get("status") == "CLOSED":
                d = r["data"]
                sid = store_by_name[d["storeName"]]
                won = d.get("winOutcome") not in (None, "NO_BIDS")
                auction[sid] = (d.get("currentLeader") if won else None, int(d.get("currentHighBid") or 0) if won else 0,
                                d.get("winOutcome"))
                round_of[sid] = int(d["roundId"])
    order = sorted(round_of, key=round_of.get)  # the server's round order
    for sid, (w, _, _) in auction.items():  # the auction feed must agree with the final ownership
        if w != owner.get(sid):
            raise SystemExit(f"store {sid}: auction feed says {w}, results.json says {owner.get(sid)}")
    return {"res": res, "game": game, "names": names, "tindex": tindex, "recs": recs, "auction": auction,
            "auction_order": order, "owner": owner, "store_by_name": store_by_name}


def script_of(run: dict, name: str) -> tuple[dict, list[dict]]:
    """Flight record of one team -> script params; also returns the replayed action list (for the report)."""
    tindex, names = run["tindex"], run["names"]
    bids: dict[str, int] = {}
    for sid, (winner, price, _) in run["auction"].items():
        if winner is None or price <= 0:
            continue
        bids[str(sid)] = price if winner == name else max(0, price - 1)
    # contract ids: POST responses are not recorded, so read them from the `contracts` events and match
    # each id to this team's accepted POST with the same fields and endTick = submit tick + duration
    seen_ids: dict[int, dict] = {}
    for r in run["recs"][name]:
        if r.get("k") == "event" and r.get("event") == "contracts":
            for c in (r.get("data") or {}).get("contracts") or []:
                seen_ids.setdefault(int(c["contractId"]), c)
    prices, orders, cancels, log = [], [], [], []
    tick, playing = 0, False
    for r in run["recs"][name]:
        k = r.get("k")
        if k == "event" and r.get("event") == "tick":
            d = r["data"]
            if d.get("phase") == "PLAYING":
                playing, tick = True, int(d["tick"])
            continue
        if k != "action" or not playing or not (200 <= int(r.get("status") or 0) < 300):
            continue
        path, body, m = r["path"], r.get("body") or {}, r["method"]
        if m == "PUT" and path.startswith("/stores/") and path.endswith("/pricing"):
            sid = int(path.split("/")[2])
            prices.append({"tick": tick, "store_id": sid, "price": int(body["price"])})
        elif m == "POST" and path == "/contracts":
            orders.append({"tick": tick, "supplier_id": int(body["supplierId"]), "store_id": int(body["storeId"]),
                           "qty": int(body["quantityPerTick"]), "price": int(body["offeredPrice"]),
                           "duration": int(body["durationTicks"])})
        elif m == "DELETE" and path.startswith("/contracts/"):
            cancels.append({"tick": tick, "cid": int(path.split("/")[2])})
        else:
            continue
        log.append({"tick": tick, "method": m, "path": path})
    nth_of: dict[int, int] = {}
    late = 0  # orders the server stamped one tick later than the bot's last seen tick
    used: set[int] = set()
    for cid in sorted(seen_ids):
        c = seen_ids[cid]
        key = (int(c["supplierId"]), int(c["storeId"]), int(c["quantityPerTick"]), int(c["offeredPrice"]),
               int(c["durationTicks"]))
        for i, o in enumerate(orders):
            if i in used or (o["supplier_id"], o["store_id"], o["qty"], o["price"], o["duration"]) != key:
                continue
            server_tick = int(c["endTick"]) - o["duration"]
            if server_tick not in (o["tick"], o["tick"] + 1):
                continue
            used.add(i)
            nth_of[cid] = i
            if server_tick != o["tick"]:
                late += 1
                o["tick"] = server_tick  # the server's stamp is the truth
            break
    # keep submission order (= engine contract id order) after any tick fix
    order_ix = sorted(range(len(orders)), key=lambda i: (orders[i]["tick"], i))
    remap = {old: new for new, old in enumerate(order_ix)}
    orders = [orders[i] for i in order_ix]
    nth_of = {cid: remap[i] for cid, i in nth_of.items()}
    for cid, i in nth_of.items():  # equal-price queue order across teams = real contract id order
        orders[i]["key"] = cid
    for i, o in enumerate(orders):
        o.setdefault("key", 10**12 + i)  # never seen (expired before the next contracts event): last
    out_cancels, unmatched_cancels = [], 0
    for c in cancels:
        if c["cid"] in nth_of:
            out_cancels.append({"tick": c["tick"], "nth": nth_of[c["cid"]]})
        else:
            unmatched_cancels += 1
    cancels = out_cancels
    log.append({"late_orders": late, "unmatched_cancels": unmatched_cancels,
                "unmatched_orders": len(orders) - len(nth_of)})
    return {"bids": bids, "default_bid": 0, "prices": prices, "orders": orders, "cancels": cancels}, log


def real_series(run: dict) -> tuple[dict, dict]:
    """(team, tick) -> leaderboard row; (store_id, tick) -> {rating, stock} from the owner's market events."""
    lb: dict[tuple[str, int], dict] = {}
    st: dict[tuple[int, int], dict] = {}
    for name in run["names"]:
        tick = None
        for r in run["recs"][name]:
            if r.get("k") != "event":
                continue
            ev, d = r.get("event"), r.get("data") or {}
            if ev == "tick":
                tick = int(d["tick"]) if d.get("phase") == "PLAYING" else None
                if tick is not None:
                    for row in d.get("leaderboard") or []:
                        lb.setdefault((row["teamName"], tick), row)
            elif ev == "market" and tick is not None:
                for s in d.get("stores") or []:
                    st[(int(s["storeId"]), tick)] = {"rating": float(s["rating"]), "stock": int(s.get("usedShelfSpace") or 0)}
    return lb, st


def replay(run_dir: Path, real_order: bool = True) -> dict:
    """real_order=False drops the two replay hooks (server auction order, real contract-id queue ties) to
    show what they are for: the engine then shuffles both, as it does in normal simulations."""
    run = load_run(run_dir)
    names, game = run["names"], run["game"]
    scripts = {}
    actions = {}
    for n in names:
        scripts[n], actions[n] = script_of(run, n)
        if not real_order:
            for o in scripts[n]["orders"]:
                o.pop("key", None)
    extra = {"auction_order": run["auction_order"]} if real_order else {}
    cfg = {"map": "default", "settings": {**settings_of(game), **extra},
           "seed": 1, "trace": True,
           "policies": [{"name": "script", "params": scripts[n]} for n in names]}
    if game.get("mapName") not in (None, "Default"):
        raise SystemExit(f"map {game.get('mapName')} not supported yet (Default only)")
    sim = engine.run_one(cfg)
    ids = sim["store_ids"]
    # auction check
    auc_ok, auc_rows = 0, []
    sim_auc = {a["store_id"]: (names[a["winner"]] if a["winner"] >= 0 else None, a["price"]) for a in sim["auction"]}
    for sid, (w, p, _) in sorted(run["auction"].items()):
        sw, sp = sim_auc.get(sid, (None, 0))
        ok = (w == sw) and (w is None or p == sp)
        auc_ok += ok
        auc_rows.append({"store_id": sid, "real": [w, p], "sim": [sw, sp], "ok": ok})
    # per-tick diffs
    lb, st = real_series(run)
    T = game["playingTicks"]
    sim_lb = {(names[r["team"]], r["tick"]): r for r in sim["team_ticks"]}
    team_rows, first_div = [], None
    for tick in range(1, T + 1):
        for n in names:
            real = lb.get((n, tick))
            s = sim_lb.get((n, tick))
            if real is None or s is None:
                continue
            row = {"tick": tick, "team": n, "real_score": real["score"], "sim_score": s["score"],
                   "real_cash": real["balance"], "sim_cash": s["cash"],
                   "real_rev": real["totalRevenue"], "sim_rev": s["revenue"]}
            row["exact"] = row["real_score"] == row["sim_score"] and row["real_cash"] == row["sim_cash"] \
                and row["real_rev"] == row["sim_rev"]
            team_rows.append(row)
            if not row["exact"] and first_div is None:
                first_div = row
    sim_store = {}
    for r in sim.get("ticks", []):
        sim_store[(r["store_id"], r["tick"])] = {"rating": r["rating_after"], "stock": r["stock_before"] - r["sold"],
                                                 "sold": r["sold"], "price": r["price"]}
    store_rows, first_store_div = [], None
    for (sid, tick), real in sorted(st.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        s = sim_store.get((sid, tick))
        if s is None:
            continue
        ok = abs(real["rating"] - s["rating"]) < 1e-6 and real["stock"] == s["stock"]
        store_rows.append({"tick": tick, "store_id": sid, "real": real, "sim": s, "exact": ok})
        if not ok and first_store_div is None:
            first_store_div = store_rows[-1]
    n_exact = sum(r["exact"] for r in team_rows)
    return {
        "run": str(run_dir), "teams": names, "playing_ticks": T,
        "auction": {"rounds": len(auc_rows), "matching": auc_ok, "rows": auc_rows},
        "actions": {n: {"prices": len(scripts[n]["prices"]), "orders": len(scripts[n]["orders"]),
                        "cancels": len(scripts[n]["cancels"]), **actions[n][-1]} for n in names},
        "team_ticks": {"n": len(team_rows), "exact": n_exact,
                       "exact_pct": round(100.0 * n_exact / max(1, len(team_rows)), 2),
                       "max_abs_score_diff": max((abs(r["real_score"] - r["sim_score"]) for r in team_rows), default=0),
                       "first_divergence": first_div, "rows": team_rows},
        "store_ticks": {"n": len(store_rows), "exact": sum(r["exact"] for r in store_rows),
                        "first_divergence": first_store_div, "rows": store_rows},
        "final": {n: {"real": next((r["finalScore"] for r in run["res"]["standings"] if r["teamName"] == n), None),
                      "sim": sim["scores"][i]} for i, n in enumerate(names)},
        "store_ids": ids,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--out", type=Path, default=None, help="write the full report JSON here")
    ap.add_argument("--shuffled", action="store_true",
                    help="ablation: let the engine shuffle the auction order and equal-price queue ties")
    a = ap.parse_args(argv)
    rep = replay(a.run, real_order=not a.shuffled)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(rep, indent=1), encoding="utf-8")
    tt, sti, au = rep["team_ticks"], rep["store_ticks"], rep["auction"]
    print(f"auction: {au['matching']}/{au['rounds']} rounds identical (winner + price)")
    print(f"actions replayed: {rep['actions']}")
    print(f"team-ticks: {tt['exact']}/{tt['n']} exact ({tt['exact_pct']}%), max |score diff| {tt['max_abs_score_diff']}")
    print(f"store-ticks: {sti['exact']}/{sti['n']} exact (rating + stock)")
    print(f"final: {rep['final']}")
    if tt["first_divergence"]:
        print("first team divergence:", tt["first_divergence"])
    if sti["first_divergence"]:
        print("first store divergence:", sti["first_divergence"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
