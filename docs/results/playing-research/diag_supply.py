"""Supply/stock diagnostics for the champion on the final shape (run from bots/).

Plays N games (20 seats, 40-store maps, T announced) with ONE champion seat wrapped in `record`,
then measures from its flight record where money/units go:
  queue_ticks      prepaid ticks lost while a contract waited QUEUED (start - submit - 1 per contract)
  expired_queued   contracts that never activated (fully lost)
  premium_share    share of spend paid above the supplier's list price
  stockout_ticks   store-ticks with 0 inventory after delivery while a price < R was posted
  full_shelf_ticks store-ticks at shelf capacity (deliveries likely discarded)
  spend_per_sold   total contract spend / units sold, relative to the cheapest list price
python diag_supply.py [games] [field]
"""
import json
import statistics
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from learn import compare  # noqa: E402
from sim import engine  # noqa: E402

CHAMP = json.loads((Path.cwd().parent / "workflow" / "champion.json").read_text(encoding="utf-8"))
OUT = Path(tempfile.gettempdir()) / "spice_diag"


def one(g: int, field: str, extra: dict) -> dict:
    OUT.mkdir(exist_ok=True)
    others = compare.field_of(field, "final")
    n = len(others) + 1
    m, st = compare._map(g, n), compare._settings(g)
    st["n_teams"] = n
    path = OUT / f"g{g}_{field}.jsonl"
    me = {"name": "record", "params": {"inner": CHAMP["strategy"], "path": str(path),
                                       "inner_params": {**CHAMP["params"], "playing_ticks": st["playing_ticks"], **extra}}}
    pols = [me] + list(others)
    r = engine.run_one({"map": m, "settings": st, "policies": pols, "seed": g})
    return analyse(path, r["scores"][0], r["stores_won"][0], st)


def analyse(path: Path, score: int, won: int, st: dict) -> dict:
    sup_price, cheapest, ticks = {}, None, []
    for line in path.read_text(encoding="utf-8").splitlines():
        j = json.loads(line)
        if j["type"] == "map":
            sup_price = {s["id"]: s["price"] for s in j["suppliers"]}
            cheapest = min(sup_price.values())
        elif j["type"] == "tick":
            ticks.append(j)
    seen, spend, premium, first_rev = {}, 0, 0, None
    for t in ticks:
        for o in t["action"]["orders"]:
            cost = o["offered_price"] * o["qty_per_tick"] * o["duration"]
            spend += cost
            premium += (o["offered_price"] - sup_price[o["supplier_id"]]) * o["qty_per_tick"] * o["duration"]
        for c in t["my_contracts"]:
            seen[c["id"]] = c  # last view of each contract
    queue_ticks = queued_units_lost = never = 0
    for c in seen.values():
        if c["active"] and c["start_tick"] >= 0:
            lost = max(0, c["start_tick"] - c["submitted_tick"] - 1)
            queue_ticks += lost
            queued_units_lost += lost * c["qty_per_tick"]
        else:
            never += 1
    stockout = full = store_ticks = 0
    for t in ticks[1:]:
        for s in t["my_stores"]:
            store_ticks += 1
            if s["inventory"] == 0 and s["price"] < 1_000_000:
                stockout += 1
            if s["inventory"] >= s["shelf_capacity"]:
                full += 1
    min_cash = min((t["cash"] for t in ticks[1:]), default=0)
    # utilization of all suppliers (sum used / sum capacity), mean over ticks
    caps = sum(sup_cap.values()) if (sup_cap := {}) else 0
    so_ticks = [t["tick"] for t in ticks[1:] if any(s["inventory"] == 0 and s["price"] < 1_000_000 for s in t["my_stores"])]
    me = ticks[-1]["my_team"] if ticks else 0
    revenue = ticks[-1]["team_revenue"][me] if ticks else 0
    return {"score": score, "won": won, "T": st["playing_ticks"], "spend": spend, "revenue": revenue,
            "premium_share": premium / spend if spend else 0, "queue_ticks": queue_ticks,
            "queued_units_lost": queued_units_lost, "never_active": never, "contracts": len(seen),
            "stockout_share": stockout / store_ticks if store_ticks else 0,
            "full_share": full / store_ticks if store_ticks else 0,
            "spend_over_rev": spend / revenue if revenue else 0, "cheapest": cheapest,
            "min_cash": min_cash, "so_first": so_ticks[:3], "so_last": so_ticks[-3:], "so_n": len(so_ticks),
            "ratings_end": [round(s["rating"], 2) for s in ticks[-1]["my_stores"]] if ticks else [],
            "dpc": st["demand_per_customer"], "k": st["elasticity_k"]}


def main():
    games = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    field = sys.argv[2] if len(sys.argv) > 2 else "mix"
    extra = json.loads(Path(sys.argv[3]).read_text()) if len(sys.argv) > 3 else {}
    with ProcessPoolExecutor(max_workers=10) as ex:
        rows = [r for r in ex.map(one, range(games), [field] * games, [extra] * games) if r["won"] > 0]
    def med(k):
        return statistics.median(r[k] for r in rows)
    def mean(k):
        return statistics.mean(r[k] for r in rows)
    print(f"field={field} games with a store: {len(rows)}/{games}")
    for k in ("score", "revenue", "spend", "spend_over_rev", "premium_share", "queue_ticks", "queued_units_lost",
              "never_active", "contracts", "stockout_share", "full_share"):
        print(f"  {k:18s} median {med(k):12.4f}  mean {mean(k):12.4f}")
    print("worst stockout games:")
    for r in sorted(rows, key=lambda r: -r["stockout_share"])[:8]:
        print(f"  so={r['stockout_share']:.2f} n={r['so_n']} T={r['T']} first={r['so_first']} last={r['so_last']} "
              f"min_cash={r['min_cash']} score={r['score']} ratings={r['ratings_end']} dpc={r['dpc']} k={r['k']}")


if __name__ == "__main__":
    main()
