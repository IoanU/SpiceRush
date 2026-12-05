"""X25 diagnosis of a simulator snapshot + its bot logs. Usage: python diag_snap.py snapshot.json logdir"""
import collections
import json
import re
import sys
from pathlib import Path

s = json.load(open(sys.argv[1], encoding="utf-8"))
logdir = Path(sys.argv[2])
bots = {b["teamName"]: b["bot"] for b in s["bots"]} if s.get("bots") else json.load(open(sys.argv[3]))
fin, fails, other_warn = {}, collections.Counter(), collections.Counter()
if (logdir / "summary.json").exists():
    for r in json.load(open(logdir / "summary.json"))["standings"]:
        fin[r["team"]] = {"score": r["score"], "totalRevenue": r.get("revenue", 0)}
for f in logdir.glob("*.log"):
    team = f.stem.replace("_", " ")
    for ln in f.read_text(encoding="utf-8", errors="replace").splitlines():
        if "FINISHED" in ln and "entry=" in ln:
            fin[team] = json.loads(ln.split("entry=", 1)[1])
        elif "Insufficient balance" in ln:
            fails[team] += 1
        elif "WARNING" in ln:
            other_warn[(team, re.sub(r"\d+", "N", ln.split("spicebot_cpp:", 1)[1])[:70])] += 1
sup = {x["id"]: x for x in s["suppliers"]}
zones_of = collections.defaultdict(list)
zpop = {}
for z in s["zones"]:
    zpop[z["name"]] = z["population"]
    for st in z["stores"]:
        zones_of[st].append(z["name"])
stores = collections.defaultdict(list)
for st in s["stores"]:
    stores[st["owner"]].append(st)
cons = collections.defaultdict(list)
for c in s["contracts"]:
    cons[c["team"]].append(c)
paid = {}
for r in s["auctionRounds"]:
    if r.get("winner"):
        paid.setdefault(r["winner"], []).append(r["price"])

print("supplier id price cap used")
for x in s["suppliers"]:
    print(f"  {x['name'][-10:]} {x['pricePerUnit']:>4} {x['capacityPerTick']:>6} {x['usedCapacity']:>6}")
rows = []
for team in sorted(bots, key=lambda t: -fin.get(t, {}).get("score", 0)):
    e = fin.get(team, {})
    cs = cons[team]
    st = collections.Counter(c["status"] for c in cs)
    units = sum(c["quantityPerTick"] * ((c.get("cancelledTick") or c["endTick"]) - c["startTick"] + 1)
                for c in cs if c["status"] != "REJECTED" and c.get("startTick") is not None)
    over = [c["offeredPrice"] - sup[c["supplierId"]]["pricePerUnit"] for c in cs]
    sts = stores.get(team, [])
    pop = sum(sum(zpop[z] / max(1, len([1 for q in s["stores"] if z in zones_of[q["name"]] and q["owner"]]))
                  for z in zones_of[x["name"]]) for x in sts)
    rows.append(team)
    print(f"{team:14} {bots[team]:16} score {e.get('score', 0)/1e6:5.2f}M rev {e.get('totalRevenue', 0)/1e6:5.2f}M "
          f"stores {len(sts)} paid {paid.get(team, [])} ratings {[x['rating'] for x in sts]} "
          f"price {[x['prices'] for x in sts]} inv_end {[x['inventory'] for x in sts]} shelf {[x['shelfCapacity'] for x in sts]} "
          f"zones {[len(zones_of[x['name']]) for x in sts]} popshare {pop:.0f} contracts {dict(st)} "
          f"units~{units} over_sup_price med {sorted(over)[len(over)//2] if over else '-'} insuff {fails[team]}")
print("\nother warnings:")
for (t, w), n in sorted(other_warn.items()):
    print(f"  {t:14} {bots[t]:14} {n:3} {w}")
