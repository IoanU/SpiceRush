import csv, json, sys
from pathlib import Path
from collections import defaultdict
g = Path(sys.argv[1]); me = sys.argv[2]; db = g / "db"
rd = lambda p: list(csv.DictReader(open(p, encoding="utf-8")))
gj = json.load(open(g / "game.json", encoding="utf-8")); gid = str((gj.get("status") or gj)["gameId"])
teams = {t["ID"]: t["NAME"] for t in rd(db / "teams.csv")}
rounds = [r for r in rd(db / "auction_rounds.csv") if r["GAME_ID"] == gid]
sids = {r["STORE_ID"] for r in rounds}
zs = defaultdict(list)
for z in rd(db / "zone_stores.csv"):
    if z["STORE_ID"] in sids: zs[z["ZONE_ID"]].append(z["STORE_ID"])
pop = {z["ID"]: int(z["POPULATION"]) for z in rd(db / "zones.csv")}
pot = defaultdict(float)
for zid, ss in zs.items():
    for s in ss: pot[s] += pop.get(zid, 0) / len(ss)
prank = {s: i + 1 for i, s in enumerate(sorted(sids, key=lambda s: -pot[s]))}
bids = defaultdict(list)
rids = {r["ID"] for r in rounds}
for b in rd(db / "auction_bids.csv"):
    if b["ROUND_ID"] in rids: bids[b["ROUND_ID"]].append((teams.get(b["TEAM_ID"]), int(b["AMOUNT"])))
myid = [k for k, v in teams.items() if v == me][0]
print(f"{'rd':>3} {'pot rank':>8} {'winner':14} {'price':>7} {'our max bid':>11} {'#bidders':>8}")
for i, r in enumerate(sorted(rounds, key=lambda r: int(r["ID"]))):
    bb = bids[r["ID"]]; mine = max([a for t, a in bb if t == me], default=None)
    w = teams.get(r["WINNER_TEAM_ID"], "-")
    print(f"{i+1:>3} {prank[r['STORE_ID']]:>8} {w:14} {int(r['WINNING_BID'] or 0):>7,} {('%7d' % mine) if mine is not None else '      -':>11} {len({t for t,_ in bb}):>8}")
