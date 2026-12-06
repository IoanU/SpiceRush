"""Stage 2: expected competition. Learn P(a store gets an owner) and plug it into the mechanics value (run from bots/).

For EVERY store of a game (owned or not): its mechanics value at the priors with all stores owned (v), its value
rank percentile within the game (top = 1), the scarcity q = 2 x teams / stores, zones served, stores per zone.
  1. logistic regression P(owned | features)  (fitted on train games, coefficients printed = the formula)
  2. expected customers of store s = sum_z pop_z / (1 + sum_{j in z, j != s} P(owned_j))
     -> th_comp = mechanics value with those customers (priors dpc 1.5 / k 3)
  3. evaluate on held-out games, on the stores owned by our-PLAYING seats: R2 and within-game Spearman,
     against th_prior (scarcity q for every store) and th_final (true final owners)
    python competition.py data.jsonl features.npz
"""
import json, sys
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression

sys.path.insert(0, str(Path.cwd()))
from sim import engine  # noqa: E402
sys.path.insert(0, str(Path(__file__).parent))
from features import theory  # noqa: E402

OURS = {"champion", "value_bidder", "bid_uniform", "bid_global", "bid_top2", "bid_live3"}


def game_rows(game):
    m = engine.eval_kernel({"op": "generate_map", "seed": game["seed"], "players": game["P"],
                            "stores_per_player": game["spp"]})
    T = game["settings"]["playing_ticks"]
    pop = {z["id"]: z["population"] for z in m["zones"]}
    members = {z["id"]: [] for z in m["zones"]}
    for s in m["stores"]:
        for zid in s["zones"]:
            members[zid].append(s["id"])
    prices = [s["price"] for s in m["suppliers"]]
    avg_w, minp = sum(prices) / len(prices), min(prices)
    owner = {a["store_id"]: a["winner"] for a in game["auction"] if a["winner"] is not None and a["winner"] >= 0}
    n, P = len(m["stores"]), game["P"]
    q = min(1.0, 2 * P / n)
    eq = {s["id"]: sum(pop[z] / len(members[z]) for z in s["zones"]) for s in m["stores"]}
    v = {s["id"]: theory(eq[s["id"]], 1.5, 3.0, avg_w, minp, s["shelf_capacity"], T) for s in m["stores"]}
    order = sorted(v, key=lambda i: v[i])
    pct = {sid: (r + 1) / n for r, sid in enumerate(order)}  # 1 = best store of the game
    rows = []
    for s in m["stores"]:
        sid = s["id"]
        rows.append({"seed": game["seed"], "store": sid, "owned": int(sid in owner),
                     "ours": int(sid in owner and game["lineup"][owner[sid]] in OURS),
                     "pct": pct[sid], "q": q, "zones": len(s["zones"]),
                     "members": np.mean([len(members[z]) for z in s["zones"]]), "logv": np.log(max(v[sid], 1.0)),
                     "zone_list": s["zones"], "shelf": s["shelf_capacity"]})
    return rows, pop, members, avg_w, minp, T


def main():
    data, feats = Path(sys.argv[1]), Path(sys.argv[2])
    games = [json.loads(l) for l in open(data, encoding="utf-8")]
    allrows, ctx = [], {}
    for g in games:
        rows, pop, members, avg_w, minp, T = game_rows(g)
        allrows.extend(rows)
        ctx[g["seed"]] = (pop, members, avg_w, minp, T)
    seed = np.array([r["seed"] for r in allrows])
    test = (seed * 2654435761 % 100) < 30
    F = lambda r: [r["pct"], r["pct"] ** 2, r["q"], r["pct"] * r["q"], r["zones"], r["members"], r["logv"]]
    names = ["pct", "pct^2", "q", "pct*q", "zones", "members", "log v"]
    Xc = np.array([F(r) for r in allrows])
    yc = np.array([r["owned"] for r in allrows])
    lr = LogisticRegression(max_iter=2000).fit(Xc[~test], yc[~test])
    p = lr.predict_proba(Xc)[:, 1]
    print(f"stores {len(allrows)}, owned {yc.mean():.1%}; logistic P(owned) held-out accuracy "
          f"{((p[test] > 0.5) == yc[test]).mean():.3f} (always-owned baseline {max(yc[test].mean(), 1 - yc[test].mean()):.3f})")
    print("  logit P(owned) = %.3f" % lr.intercept_[0] + "".join(f" {c:+.3f} x {n}" for c, n in zip(lr.coef_[0], names)))
    for lo, hi in ((0, 0.25), (0.25, 0.5), (0.5, 0.75), (0.75, 1.01)):
        sel = (Xc[:, 0] > lo) & (Xc[:, 0] <= hi)
        print(f"  value percentile ({lo:.2f}, {hi:.2f}]: owned {yc[sel].mean():.1%}  predicted {p[sel].mean():.1%}")
    P_own = {(r["seed"], r["store"]): pp for r, pp in zip(allrows, p)}

    z = np.load(feats)
    cols = list(z["columns"])
    X = z["data"]
    col = lambda n: X[:, cols.index(n)]
    # auction order and final owners per game (for the dynamic, auction-time view)
    order = {g["seed"]: {a["store_id"]: a["order"] for a in g["auction"]} for g in games}
    owned = {g["seed"]: {a["store_id"] for a in g["auction"] if a["winner"] is not None and a["winner"] >= 0} for g in games}
    th_comp = np.empty(len(X))
    th_dyn_q = np.empty(len(X))
    th_dyn_p = np.empty(len(X))
    th_dyn_qt = np.empty(len(X))
    # the bot's dynamic scarcity at each store's auction: free slots of all teams / stores not yet auctioned
    qt = {}
    for g in games:
        P, n = g["P"], len(g["auction"])
        got = [0] * P
        for a in sorted(g["auction"], key=lambda a: a["order"]):
            remaining = n - a["order"]
            slots = sum(max(0, 2 - x) for x in got)
            qt[(g["seed"], a["store_id"])] = min(1.0, slots / remaining) if remaining > 0 else 1.0
            if a["winner"] is not None and a["winner"] >= 0:
                got[a["winner"]] += 1
    for i in range(len(X)):
        s, sid = int(col("seed")[i]), int(col("store")[i])
        pop, members, avg_w, minp, T = ctx[s]
        zl = [zid for zid, mem in members.items() if sid in mem]
        cust = sum(pop[zz] / (1 + sum(P_own[(s, j)] for j in members[zz] if j != sid)) for zz in zl)
        th_comp[i] = theory(cust, 1.5, 3.0, avg_w, minp, col("A_shelf")[i], T)
        # dynamic: stores auctioned BEFORE ours are known (owned or not); later ones expected (q or learned P)
        o, own, q = order[s], owned[s], col("A_q")[i]
        q_t = qt[(s, sid)]
        cq = cp = ct = 0.0
        for zz in zl:
            known = sum(1 for j in members[zz] if j != sid and o[j] < o[sid] and j in own)
            later = [j for j in members[zz] if j != sid and o[j] > o[sid]]
            cq += pop[zz] / (1 + known + q * len(later))
            cp += pop[zz] / (1 + known + sum(P_own[(s, j)] for j in later))
            ct += pop[zz] / (1 + known + q_t * len(later))
        th_dyn_q[i] = theory(cq, 1.5, 3.0, avg_w, minp, col("A_shelf")[i], T)
        th_dyn_p[i] = theory(cp, 1.5, 3.0, avg_w, minp, col("A_shelf")[i], T)
        th_dyn_qt[i] = theory(ct, 1.5, 3.0, avg_w, minp, col("A_shelf")[i], T)
    y, fs = col("target"), col("seed").astype(np.int64)
    ft = (fs * 2654435761 % 100) < 30

    def ranks(a):
        o = np.argsort(a, kind="stable")
        r = np.empty(len(a))
        r[o] = np.arange(len(a))
        return r

    def within(pred):
        vals = []
        for g in np.unique(fs[ft]):
            mm = ft & (fs == g)
            if mm.sum() >= 4:
                vals.append(np.corrcoef(ranks(pred[mm]), ranks(y[mm]))[0, 1])
        return np.nanmean(vals)

    for name, x in (("th_prior (scarcity q for every store)", col("th_prior")), ("th_comp (learned P(owned))", th_comp),
                    ("th_dyn_q (earlier known + static q later)", th_dyn_q),
                    ("th_dyn_qt (earlier known + dynamic q_t) = A1", th_dyn_qt),
                    ("th_dyn_p (earlier known + learned P later)", th_dyn_p),
                    ("th_final (true final owners)", col("th_final"))):
        a = (x[~ft] @ y[~ft]) / (x[~ft] @ x[~ft])
        ss = ((y[ft] - a * x[ft]) ** 2).sum() / ((y[ft] - y[ft].mean()) ** 2).sum()
        print(f"  {name:40s} R2 {1 - ss:.3f}  within-game {within(x):.3f}")
    np.save(Path(feats).with_name("th_comp.npy"), th_comp)


if __name__ == "__main__":
    main()
