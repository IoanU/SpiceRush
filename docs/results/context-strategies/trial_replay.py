"""Counterfactual replay of trial Game 4's auction with a catalog bot in seat 'ioan 1' (sim decision code, bid_cap op).
Real rounds in real order; our cap from the policy given what has happened so far; we win a round when our cap beats
the highest bid of the other teams (we pay that bid + 1), otherwise the real winner keeps it. Rivals do not react."""
import csv, json, sys
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, sys.argv[1])          # bots/
from sim import engine
from learn import replay
G = Path(sys.argv[2]); bots = sys.argv[3].split(","); me = sys.argv[4] if len(sys.argv) > 4 else "ioan 1"
db = G / "db"; rd = lambda p: list(csv.DictReader(open(p, encoding="utf-8")))
gid = str(json.load(open(G / "game.json", encoding="utf-8"))["status"]["gameId"])
world = json.load(open(G / "world.json", encoding="utf-8"))
teams = {t["ID"]: t["NAME"] for t in rd(db / "teams.csv")}
rounds = sorted([r for r in rd(db / "auction_rounds.csv") if r["GAME_ID"] == gid], key=lambda r: int(r["ID"]))
order = [r["STORE_ID"] for r in rounds]
sids = set(order)
zs = defaultdict(list)
for z in rd(db / "zone_stores.csv"):
    if z["STORE_ID"] in sids: zs[z["STORE_ID"]].append(int(z["ZONE_ID"]))
zones_used = sorted({z for v in zs.values() for z in v})
pop = {int(z["ID"]): int(z["POPULATION"]) for z in rd(db / "zones.csv")}
shelf = {s["ID"]: int(s["SHELF_CAPACITY"]) for s in rd(db / "stores.csv")}
sup = [{"id": s["id"], "price": s["pricePerUnit"], "capacity": s["capacityPerTick"]} for s in world["suppliers"]]
m = {"zones": [{"id": z, "population": pop[z]} for z in zones_used],
     "stores": [{"id": int(s), "shelf_capacity": shelf[s], "zones": zs[s]} for s in order], "suppliers": sup}
# potential rank
members = defaultdict(int)
for s in order:
    for z in zs[s]: members[z] += 1
pot = {s: sum(pop[z] / members[z] for z in zs[s]) for s in order}
prank = {s: i + 1 for i, s in enumerate(sorted(order, key=lambda s: -pot[s]))}
bids = defaultdict(list)
rid = {r["ID"] for r in rounds}
for b in rd(db / "auction_bids.csv"):
    if b["ROUND_ID"] in rid: bids[b["ROUND_ID"]].append((teams[b["TEAM_ID"]], int(b["AMOUNT"])))
team_names = sorted({teams[r["WINNER_TEAM_ID"]] for r in rounds if r["WINNER_TEAM_ID"]} | {me})
tidx = {n: i for i, n in enumerate(team_names)}
n_teams = len({t for t in teams.values()} & {teams.get(r["WINNER_TEAM_ID"]) for r in rounds} | {me}) if False else int(sys.argv[5]) if len(sys.argv) > 5 else 12
for bot in bots:
    spec = replay.spec_of(bot, 0)
    winner = [-2] * len(order); price = [0] * len(order); cash = 100000; owned = 0; log = []
    for i, r in enumerate(rounds):
        rival_max = max([a for t, a in bids[r["ID"]] if t != me], default=0)
        real_w = teams.get(r["WINNER_TEAM_ID"]) if r["WINNER_TEAM_ID"] else None
        cap = 0
        if owned < 2:
            out = engine.eval_kernel({"op": "bid_cap", "map": m, "policy": spec, "team": tidx[me], "seed": 1,
                                      "obs": {"store_index": i, "cash": cash, "owned": owned, "rounds_left": len(rounds) - 1 - i,
                                              "n_teams": n_teams, "max_stores_per_team": 2, "high_bid": 0,
                                              "closed_winner": winner, "closed_price": price}})
            cap = out["cap"]
        if cap > rival_max and cap > 0:
            paid = rival_max + 1; winner[i] = tidx[me]; price[i] = paid; cash -= paid; owned += 1; res = f"WIN  {paid:>7,}"
        else:
            if real_w and real_w != me: winner[i] = tidx[real_w]; price[i] = int(r["WINNING_BID"] or 0)
            else: winner[i] = -1  # unsold (or it was ours in reality, but this bot did not want it)
            res = f"lost to {real_w or 'nobody'}" if real_w and real_w != me else "unsold"
        log.append(f"  rd {i+1:>2} pot#{prank[r['STORE_ID']]:>2}  cap {cap:>7,}  rivals max {rival_max:>7,}  {res}")
    mine = [(prank[order[i]], price[i]) for i in range(len(order)) if winner[i] == tidx[me]]
    print(f"\n#### {replay.label_of(bot)}: stores won (pot rank, price) {mine}, cash left {cash:,}")
    print("\n".join(log))
