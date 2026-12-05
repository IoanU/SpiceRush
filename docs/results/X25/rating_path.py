"""Rating path per bot type from one team's flight record (zone-stats are public). Usage: rating_path.py run_dir bots.json"""
import collections
import glob
import json
import sys

run, bots = sys.argv[1], json.load(open(sys.argv[2]))
f = sorted(glob.glob(f"{run}/Team_Alpha/*.jsonl"))[0]
ticks = [1, 10, 25, 50, 75, 100, 150, 200, 300, 400, 499]
by_tick = {}
tick = 0
for ln in open(f, encoding="utf-8"):
    e = json.loads(ln)
    if e.get("event") == "tick":
        tick = e["data"].get("tick", tick)
    if e.get("event") == "zone-stats" and tick in ticks:
        r = {}
        for z in e["data"]["zones"]:
            for s in z["stores"]:
                if s.get("ownerTeam"):
                    r[s["storeId"]] = (s["ownerTeam"], s["rating"])
        by_tick[tick] = r
print("bot              " + " ".join(f"{t:>5}" for t in ticks))
types = sorted(set(bots.values()))
for ty in types:
    row = []
    for t in ticks:
        v = [rt for (tm, rt) in by_tick.get(t, {}).values() if bots.get(tm) == ty]
        row.append(f"{sum(v) / len(v):5.2f}" if v else "    -")
    print(f"{ty:16} " + " ".join(row))
