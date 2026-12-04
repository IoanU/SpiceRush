"""M4 dataset generator (engine games -> parquet), until X's shards (SIGNAL SHARDS) arrive.

Each game g: Las Vegas map for n players (X4 generator; every 5th game the Default map), hidden
settings from the Monte Carlo prior, a random lineup from POOL (CRN-free: diversity is the point).

stores.parquet  one row per (game, store): AUCTION-TIME features only (what a bot can see:
                map structure, public auction settings, round order) + targets
                price (clearing price, 0 = unsold), sold (bool), profit (realized store profit),
                winner_policy; hidden settings kept in h_* columns (never used as features)
ticks.parquet   one row per (game, store, tick) from traced games: customers, price, stock_before,
                rating_before, avg_w -> sold, willing (next-tick sales task)

    uv run python -m learn.datagen --games 6000 --trace-games 600 --out ../data/m4
"""

from __future__ import annotations

import argparse
import os
import random
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

from sim import engine

TUNED = {"a1_haircut": 0.193, "a1_wc_cycles": 0.477, "s2_min_margin": -0.047, "stock_buffer_frac": 0.3,
         "must_win_cap_frac": 0.59, "must_win_rounds_left": 6, "reserve_cash": 36474, "cash_shrink_qty": True,
         "s2_frontload": True, "must_win_spread": True}
POOL = ["baseline", "baseline", {"name": "auction_a1", "params": TUNED}, "auction_a1", "zoo_aggressive",
        "zoo_passive", "zoo_undercut", "zoo_premium", "zoo_go", "zoo_random"]


def pname(p) -> str:
    if isinstance(p, str):
        return p
    return p["name"] + ("_tuned" if p.get("params") == TUNED else "")


def store_features(m: dict, settings: dict, n_teams: int) -> list[dict]:
    zones = {z["id"]: z["population"] for z in m["zones"]}
    members = {}
    for s in m["stores"]:
        for z in s["zones"]:
            members[z] = members.get(z, 0) + 1
    prices = [k["price"] for k in m["suppliers"]]
    caps = [k["capacity"] for k in m["suppliers"]]
    total_pop = sum(zones.values())
    n_stores = len(m["stores"])
    cap = settings["max_stores_per_team"]
    rows = []
    for i, s in enumerate(m["stores"]):
        zp = [zones[z] for z in s["zones"] if z in zones]
        zm = [members[z] for z in s["zones"] if z in members]
        share = sum(p / mm for p, mm in zip(zp, zm))  # population per store in its zones
        rows.append({
            "store_index": i, "shelf": s["shelf_capacity"], "n_zones": len(zp), "zone_pop_sum": sum(zp),
            "zone_pop_max": max(zp, default=0), "members_mean": sum(zm) / len(zm) if zm else 0,
            "members_max": max(zm, default=0), "pop_per_store": share, "shelf_over_share": s["shelf_capacity"] / max(1.0, share),
            "n_stores": n_stores, "n_zone_stores": sum(1 for x in m["stores"] if x["zones"]), "n_zones_map": len(zones),
            "total_pop": total_pop, "n_teams": n_teams, "max_stores_per_team": cap,
            "scarcity": n_teams * cap / max(1, sum(1 for x in m["stores"] if x["zones"])),
            "avg_w": sum(prices) / len(prices), "min_w": min(prices), "supply_per_pop": sum(caps) / max(1, total_pop),
            "zone_parallel": int(settings["auction"] == "ZONE_PARALLEL"),
        })
    return rows


def one_game(g: int, trace: bool) -> tuple[list[dict], list[dict]]:
    rng = random.Random(104729 * g + 7)
    n = rng.choice([4, 6, 8, 10, 12])
    st = engine.eval_kernel({"op": "sample_settings", "seed": g})
    settings = {k: st[k] for k in ("playing_ticks", "max_stores_per_team", "demand_per_customer", "elasticity_k",
                                   "cancel_penalty_pct", "initial_rating")}
    settings["auction"] = "ZONE_PARALLEL" if st["zone_parallel"] else "SEQUENTIAL"
    m = engine.eval_kernel({"op": "default_map"}) if g % 5 == 0 else engine.eval_kernel(
        {"op": "generate_map", "seed": g, "players": n, "stores_per_player": 2})
    lineup = [rng.choice(POOL) for _ in range(n)]
    r = engine.run_one({"map": m, "settings": settings, "policies": lineup, "seed": g, "trace": trace})
    feats = store_features(m, settings, n)
    by_store = {a["store_index"]: a for a in r["auction"]}
    rows = []
    for f in feats:
        a = by_store.get(f["store_index"])
        w = a["winner"] if a else -2
        rows.append({**f, "game": g, "map_seed": g, "order": a["order"] if a else -1,
                     "order_frac": (a["order"] / max(1, len(r["auction"]) - 1)) if a else -1,
                     "price": a["price"] if a and w >= 0 else 0, "sold": int(w >= 0),
                     "profit": r["store_profit"][f["store_index"]] if w >= 0 else 0,
                     "winner_policy": pname(lineup[w]) if w >= 0 else "",
                     "h_ticks": settings["playing_ticks"], "h_dpc": settings["demand_per_customer"],
                     "h_k": settings["elasticity_k"], "h_penalty": settings["cancel_penalty_pct"]})
    ticks = []
    if trace:
        avg_w = feats[0]["avg_w"]
        for t in r["ticks"]:
            ticks.append({"game": g, "map_seed": g, "store_index": t["store_index"], "tick": t["tick"],
                          "policy": pname(lineup[t["team"]]), "customers": t["customers"], "price": t["price"],
                          "stock_before": t["stock_before"], "rating_before": t["rating_before"], "avg_w": avg_w,
                          "n_zones": feats[t["store_index"]]["n_zones"], "willing": t["willing"], "sold": t["sold"],
                          "h_dpc": settings["demand_per_customer"], "h_k": settings["elasticity_k"]})
    return rows, ticks


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=6000)
    ap.add_argument("--trace-games", type=int, default=600)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--out", type=Path, default=Path("../data/m4"))
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    stores, ticks = [], []
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        for rows, tk in ex.map(one_game, range(a.games), [g < a.trace_games for g in range(a.games)], chunksize=16):
            stores.extend(rows)
            ticks.extend(tk)
    pd.DataFrame(stores).to_parquet(a.out / "stores.parquet")
    pd.DataFrame(ticks).to_parquet(a.out / "ticks.parquet")
    print(f"stores {len(stores)} rows, ticks {len(ticks)} rows -> {a.out}")


if __name__ == "__main__":
    main()
