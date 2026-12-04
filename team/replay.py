"""Game replay for the dashboard's /map page: runs one traced game in the C++ engine.

Until MATEI's real policies are registered, the 8 teams are scripted traders (engine "script"
policy) with different bid caps, prices and order sizes: pass 1 resolves the auction, pass 2
replays the same bids plus orders and prices on the stores each team actually won.
Pass ?policies=a,b,... to use registered policies instead.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bots"))
from sim import engine as E  # noqa: E402

N_TEAMS = 8


def _scripts(m: dict, rng: random.Random, ticks: int, won: dict[int, list[int]] | None) -> list[dict]:
    sup = sorted(m["suppliers"], key=lambda s: s["price"])
    dur = max(1, int(ticks * 0.1))
    out = []
    for t in range(N_TEAMS):
        r = random.Random(rng.random() + t)
        style = {"cap": r.choice([3000, 6000, 9000, 14000]), "price": r.randint(26, 42), "fill": r.uniform(0.35, 0.9)}
        bids = {str(s["id"]): int(style["cap"] * r.uniform(0.6, 1.4)) for s in r.sample(m["stores"], 6)}
        p = {"bids": bids, "prices": [], "orders": []}
        for sid in (won or {}).get(t, []):
            shelf = next(s["shelf_capacity"] for s in m["stores"] if s["id"] == sid)
            for tick in range(0, ticks, dur):
                k = sup[(sid + tick // dur + t) % 3]
                p["orders"].append({"tick": tick, "supplier_id": k["id"], "store_id": sid,
                                    "qty": max(1, int(shelf * style["fill"] / 4)), "price": k["price"], "duration": dur})
            for tick in range(0, ticks, 10):
                p["prices"].append({"tick": tick, "store_id": sid, "price": style["price"] + r.randint(-3, 3)})
        out.append({"name": "script", "params": p})
    return out


def replay(seed: int = 1, ticks: int = 50, policies: list[str] | None = None) -> dict:
    m = E.eval_kernel({"op": "default_map"})
    settings = {"playing_ticks": ticks, "n_teams": N_TEAMS}
    base = {"map": "default", "settings": settings, "seed": seed, "trace": True}
    if policies:
        res = E.run_one({**base, "policies": (policies * N_TEAMS)[:N_TEAMS]})
        label = "registered policies: " + ", ".join(policies)
    else:
        first = E.run_one({**base, "policies": _scripts(m, random.Random(seed), ticks, None)})
        won: dict[int, list[int]] = {}
        for a in first["auction"]:
            if a["winner"] >= 0:
                won.setdefault(a["winner"], []).append(a["store_id"])
        res = E.run_one({**base, "policies": _scripts(m, random.Random(seed), ticks, won)})
        label = "8 scripted placeholder traders (real policies plug in here)"
    return {"map": m, "settings": settings, "seed": seed, "label": label, "scores": res["scores"],
            "auction": res["auction"], "ticks": res.get("ticks", []), "store_profit": res["store_profit"]}


if __name__ == "__main__":
    r = replay()
    print(r["label"], r["scores"], len(r["ticks"]), sum(x["sold"] for x in r["ticks"]))
