import csv, sys, statistics as S
from collections import defaultdict
G = sys.argv[1]; TEAMS = sys.argv[2].split(",")
rd = lambda p: list(csv.DictReader(open(f"{G}/{p}", encoding="utf-8")))
teams = {t["ID"]: t["NAME"] for t in rd("db/teams.csv")}; tid = {v: k for k, v in teams.items()}
rounds = sorted([r for r in rd("db/auction_rounds.csv") if r["GAME_ID"] == "12"], key=lambda r: int(r["ID"]))
sids = [r["STORE_ID"] for r in rounds]
zs = defaultdict(list); members = defaultdict(list)
for z in rd("db/zone_stores.csv"):
    if z["STORE_ID"] in sids: zs[z["STORE_ID"]].append(z["ZONE_ID"]); members[z["ZONE_ID"]].append(z["STORE_ID"])
pop = {z["ID"]: int(z["POPULATION"]) for z in rd("db/zones.csv")}
pot = {s: sum(pop[z] / len(members[z]) for z in zs[s]) for s in sids}
prank = {s: i + 1 for i, s in enumerate(sorted(sids, key=lambda s: -pot[s]))}
shelf = {s["ID"]: int(s["SHELF_CAPACITY"]) for s in rd("db/stores.csv")}
owner = {r["STORE_ID"]: teams.get(r["WINNER_TEAM_ID"]) for r in rounds}
won = defaultdict(list)
for i, r in enumerate(rounds, 1):
    if r["WINNER_TEAM_ID"]: won[teams[r["WINNER_TEAM_ID"]]].append((i, r["STORE_ID"], int(r["WINNING_BID"])))
tbt = defaultdict(dict)
for row in rd("teams_by_tick.csv"): tbt[row["team"]][int(row["tick"])] = row
sbt = defaultdict(dict)
for row in rd("stores_by_tick.csv"): sbt[row["store_id"]][int(row["tick"])] = row
contracts = [c for c in rd("db/contracts.csv") if c["GAME_ID"] == "12"]
for name in TEAMS:
    t = tid[name]; print(f"\n################ {name}  final score {int(tbt[name][max(tbt[name])]['score']):,}")
    for rnd, s, p in won[name]:
        rivals_in_zones = sorted({owner.get(o) for z in zs[s] for o in members[z] if o != s and owner.get(o)})
        print(f"  store {s:>3} pot#{prank[s]:<2} round {rnd:>2} paid {p:>7,} shelf {shelf[s]:>4} zones {len(zs[s])} pop/share {pot[s]:.0f}  rival owners in its zones {len(rivals_in_zones)}")
    print("  tick:      " + "".join(f"{x:>11}" for x in (0, 5, 10, 25, 50, 100, 200, 400)))
    for key in ("balance", "total_revenue", "stock_units"):
        print(f"  {key:10} " + "".join(f"{int(float(tbt[name].get(x, {}).get(key, 0) or 0)):>11,}" for x in (0, 5, 10, 25, 50, 100, 200, 400)))
    mine = [c for c in contracts if c["TEAM_ID"] == t]
    early = [c for c in mine if int(c["SUBMITTED_TICK"]) <= 10]
    print(f"  contracts: {len(mine)} total, durations median {S.median(int(c['DURATION_TICKS']) for c in mine):.0f}, cancelled {sum(c['STATUS']=='CANCELLED' for c in mine)}; "
          f"spent (qty x price x dur) {sum(int(c['QUANTITY_PER_TICK'])*int(c['OFFERED_PRICE'])*int(c['DURATION_TICKS']) for c in mine):,}")
    print("  first contracts (tick<=10): " + "; ".join(f"t{c['SUBMITTED_TICK']} store {c['STORE_ID']} {c['QUANTITY_PER_TICK']}/tick x{c['DURATION_TICKS']} @{c['OFFERED_PRICE']}" for c in sorted(early, key=lambda c: int(c['SUBMITTED_TICK']))[:8]))
    for _, s, _ in won[name]:
        ticks = sbt[s]
        first_sale = min([k for k, v in ticks.items() if v.get("sold") not in ("", "0", None)], default=None)
        pr = [int(v["price"]) for k, v in ticks.items() if v.get("price") and 20 <= k <= 400]
        fill = [int(v["sold"]) / int(v["demanded"]) for k, v in ticks.items() if v.get("demanded") not in ("", "0", None) and v.get("sold") not in ("", None)]
        print(f"  store {s:>3}: first sale tick {first_sale}, price median {S.median(pr) if pr else '-'}, rating t50/100/200/400 "
              + "/".join(f"{float(ticks.get(x, {}).get('rating', 0) or 0):.2f}" for x in (50, 100, 200, 400))
              + f", fill median {S.median(fill) if fill else 0:.2f}, revenue {int(float(ticks[max(ticks)].get('total_revenue') or 0)):,}")
