"""Per-store feature table from gen_data.py output (run from bots/).

Keeps stores owned by a seat that plays PLAYING like us (champion params). Columns:
  target       store_profit (the store's exact contribution to its owner's final score)
  A_* known at auction time, B_* hidden (map generator + game settings), C_* after the auction (competition)
  th_* mechanics-based value (customers -> willing demand -> optimal margin, shelf cap, x (T - 2)):
       th_prior  prior dpc 1.5 / k 3, competition expected from scarcity   (what the bot can compute)
       th_hidden true dpc / k,          competition expected from scarcity
       th_final  true dpc / k,          real final competition (rival-owned stores in its zones)
    python features.py data.jsonl features.npz
"""
import json, math, sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path.cwd()))
from sim import engine  # noqa: E402

OURS = {"champion", "value_bidder", "bid_uniform", "bid_global", "bid_top2", "bid_live3"}


def theory(customers, dpc, k, avg_w, c, shelf, T):
    R = k * avg_w
    if R <= c or customers <= 0:
        return 0.0
    pool = customers * dpc
    units = pool * (R - c) / (2 * R)
    price = (R + c) / 2
    if units > shelf > 0:
        units, price = shelf, R * (1 - shelf / pool)
    return max(0.0, (price - c) * units) * max(0, T - 2)


def rows_of(game):
    m = engine.eval_kernel({"op": "generate_map", "seed": game["seed"], "players": game["P"],
                            "stores_per_player": game["spp"]})
    st, gen, T = game["settings"], game["gen"], game["settings"]["playing_ticks"]
    pop = {z["id"]: z["population"] for z in m["zones"]}
    members = {z["id"]: [] for z in m["zones"]}
    for s in m["stores"]:
        for zid in s["zones"]:
            members[zid].append(s["id"])
    prices = [s["price"] for s in m["suppliers"]]
    avg_w, minp = sum(prices) / len(prices), min(prices)
    cap_total = sum(s["capacity"] for s in m["suppliers"])
    n_stores, P = len(m["stores"]), game["P"]
    owner = {}
    order = {}
    price_paid = {}
    for a in game["auction"]:
        order[a["store_id"]] = a["order"]
        if a["winner"] is not None and a["winner"] >= 0:
            owner[a["store_id"]] = a["winner"]
            price_paid[a["store_id"]] = a["price"] or 0
    q = min(1.0, P * 2 / n_stores)  # chance a store gets an owner (scarcity)
    profit = dict(zip(game["store_ids"], game["store_profit"]))
    total_pop = sum(pop.values())
    out = []
    for s in m["stores"]:
        sid = s["id"]
        if sid not in owner or game["lineup"][owner[sid]] not in OURS:
            continue
        me = owner[sid]
        zones = s["zones"]
        eq_cust = sum(pop[z] / len(members[z]) for z in zones)                          # all stores owned
        exp_cust = sum(pop[z] / (1 + q * (len(members[z]) - 1)) for z in zones)          # scarcity-expected rivals
        rivals = sum(1 for z in zones for j in members[z] if j != sid and j in owner and owner[j] != me)
        own_same = sum(1 for z in zones for j in members[z] if j != sid and owner.get(j) == me)
        fin_cust = sum(pop[z] / (1 + sum(1 for j in members[z] if j != sid and j in owner)) for z in zones)
        r = {
            "seed": game["seed"], "store": sid, "target": profit[sid], "T": T, "price_paid": price_paid[sid],
            "A_pop": sum(pop[z] for z in zones), "A_zones": len(zones), "A_shelf": s["shelf_capacity"],
            "A_eq_cust": eq_cust, "A_exp_cust": exp_cust, "A_members": sum(len(members[z]) for z in zones) / len(zones),
            "A_avg_w": avg_w, "A_minp": minp, "A_cap_per_pop": cap_total / total_pop, "A_P": P,
            "A_n_stores": n_stores, "A_q": q, "A_order": order[sid] / n_stores, "A_T": T,
            "A_pop_share": sum(pop[z] for z in zones) / total_pop,
            "B_dpc": st["demand_per_customer"], "B_k": st["elasticity_k"], "B_init_rating": st["initial_rating"],
            "B_penalty": st["cancel_penalty_pct"],
            "B_pop_per_player": gen["population_per_player"], "B_pop_var": gen["population_variation_pct"],
            "B_stores_per_zone": gen["target_stores_per_zone"], "B_multi": 1 - gen["zones_per_store"][0],
            "B_sup_count": gen["supplier_count"], "B_sup_var": gen["supplier_variation_pct"],
            "B_sup_cap_mult": gen["supplier_capacity_multiplier"], "B_base_price": gen["base_price"],
            "B_shelf_factor": gen["shelf_factor"],
            "C_rivals": rivals, "C_own_same_zone": own_same, "C_fin_cust": fin_cust,
            "C_owner_bot": game["lineup"][me],
        }
        r["th_prior"] = theory(exp_cust, 1.5, 3.0, avg_w, minp, s["shelf_capacity"], T)
        r["th_hidden"] = theory(exp_cust, st["demand_per_customer"], st["elasticity_k"], avg_w, minp, s["shelf_capacity"], T)
        r["th_final"] = theory(fin_cust, st["demand_per_customer"], st["elasticity_k"], avg_w, minp, s["shelf_capacity"], T)
        out.append(r)
    return out


def main():
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    rows = []
    with open(src, encoding="utf-8") as f:
        for line in f:
            rows.extend(rows_of(json.loads(line)))
    keys = [k for k in rows[0] if k != "C_owner_bot"]
    np.savez_compressed(dst, columns=np.array(keys), data=np.array([[r[k] for k in keys] for r in rows], dtype=float),
                        owner=np.array([r["C_owner_bot"] for r in rows]))
    print(f"{len(rows)} stores from {src.name} -> {dst.name}; columns: {len(keys)}")


if __name__ == "__main__":
    main()
