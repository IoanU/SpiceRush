import csv, json, sys, statistics as S
from pathlib import Path
from collections import defaultdict
def rd(p): return list(csv.DictReader(open(p, encoding="utf-8")))
def spearman(x, y):
    def rk(v):
        o = sorted(range(len(v)), key=lambda i: v[i]); r = [0]*len(v)
        for k, i in enumerate(o): r[i] = k
        return r
    a, b = rk(x), rk(y); n = len(x); ma, mb = S.mean(a), S.mean(b)
    num = sum((a[i]-ma)*(b[i]-mb) for i in range(n)); den = (sum((v-ma)**2 for v in a)*sum((v-mb)**2 for v in b))**.5
    return num/den if den else 0
root = Path(sys.argv[1]); out = {}
for gdir in sorted(root.iterdir()):
    g = next(gdir.iterdir()); db = g / "db"
    gj = json.load(open(g / "game.json", encoding="utf-8")); gid = (gj.get("status") or gj).get("gameId")
    rounds = [r for r in rd(db / "auction_rounds.csv") if r["GAME_ID"].strip(chr(34)) == str(gid)]
    sids = {r["STORE_ID"] for r in rounds}
    stores = {s["ID"]: s for s in rd(db / "stores.csv") if s["ID"] in sids}
    zs = defaultdict(list)
    for z in rd(db / "zone_stores.csv"):
        if z["STORE_ID"] in sids: zs[z["ZONE_ID"]].append(z["STORE_ID"])
    pop = {z["ID"]: int(z["POPULATION"]) for z in rd(db / "zones.csv")}
    pot = defaultdict(float); nz = defaultdict(int)
    for zid, ss in zs.items():
        for s in ss: pot[s] += pop.get(zid, 0) / len(ss); nz[s] += 1
    rev = defaultdict(int)
    for s in rd(db / "sales.csv"):
        if s["STORE_ID"] in sids: rev[s["STORE_ID"]] += int(s["REVENUE"] or 0)
    teams = {t["ID"]: t["NAME"] for t in rd(db / "teams.csv")}
    res = [t for t in rd(db / "team_results.csv") if t["GAME_ID"].strip(chr(34)) == str(gid)]
    score = {t["TEAM_ID"]: int(t["FINAL_SCORE"]) for t in res}
    rank = {tid: i + 1 for i, (tid, _) in enumerate(sorted(score.items(), key=lambda kv: -kv[1]))}
    own = defaultdict(list)
    for r in rounds:
        if r["WINNER_TEAM_ID"]: own[r["WINNER_TEAM_ID"]].append((r["STORE_ID"], int(r["WINNING_BID"] or 0)))
    # store-level: potential rank among all stores of the map
    allpot = sorted(sids, key=lambda s: -pot[s]); prank = {s: i + 1 for i, s in enumerate(allpot)}
    rows = []
    for tid in score:
        st = own.get(tid, [])
        rows.append({"team": teams.get(tid, tid), "rank": rank[tid], "score": score[tid], "n": len(st),
                     "pot": round(sum(pot[s] for s, _ in st)), "best_prank": min([prank[s] for s, _ in st], default=99),
                     "pranks": sorted(prank[s] for s, _ in st), "paid": sum(p for _, p in st),
                     "rev": sum(rev[s] for s, _ in st), "shelf": sum(int(stores[s]["SHELF_CAPACITY"]) for s, _ in st)})
    rows.sort(key=lambda r: r["rank"])
    owned = [r for r in rows if r["n"] > 0]
    sold = [s for s in sids if any(s == x for st in own.values() for x, _ in st)]
    price_of = {s: p for st in own.values() for s, p in st}
    print(f"\n######## {g.name}  ({len(sids)} stores, {len(score)} teams)")
    print(f"  spearman(team score, total potential) = {spearman([r['score'] for r in owned], [r['pot'] for r in owned]):+.2f}")
    print(f"  spearman(team score, best store potential rank) = {spearman([r['score'] for r in owned], [-r['best_prank'] for r in owned]):+.2f}")
    print(f"  spearman(team score, price paid) = {spearman([r['score'] for r in owned], [r['paid'] for r in owned]):+.2f}")
    print(f"  spearman(store revenue, store potential) = {spearman([rev[s] for s in sold], [pot[s] for s in sold]):+.2f}   (sold stores {len(sold)})")
    print(f"  spearman(store price, store potential) = {spearman([price_of[s] for s in sold], [pot[s] for s in sold]):+.2f}")
    print(f"  {'rank':>4} {'team':16} {'score':>9} {'n':>2} {'potential':>9} {'pot ranks':14} {'paid':>8} {'shelf':>5} {'revenue':>9}")
    for r in rows:
        print(f"  {r['rank']:>4} {r['team']:16} {r['score']:>9,} {r['n']:>2} {r['pot']:>9} {str(r['pranks']):14} {r['paid']:>8,} {r['shelf']:>5} {r['rev']:>9,}")
