"""X25 sim diagnosis of the playing phase: where does the subject (seat 0) leave money? Final shape, sniper regime,
team field. Per game: revenue, units sold / willing (fulfillment), stock-out ticks, price vs the zone
sales-weighted average of rivals, leftover stock, rating path. Usage (from bots/): python ../data/x25/sim_diag.py N params_json"""
import collections
import json
import statistics
import sys

sys.path.insert(0, ".")
from learn import compare  # noqa: E402
from sim import engine  # noqa: E402

N = int(sys.argv[1])
champ = json.load(open("../workflow/champion.json", encoding="utf-8"))
over = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
p = {**champ["params"], **over}
inner = {k: v for k, v in p.items() if not k.startswith("snipe_jump_")}
spec = {"name": "sniper", "params": {"inner": champ["strategy"], "inner_params": inner,
                                      "jump": p.get("snipe_jump_min", 1500), "jump_max": p.get("snipe_jump_max", 3000)}}
field = sys.argv[3] if len(sys.argv) > 3 else "mix"
agg = collections.defaultdict(list)
for g in range(8_800_000, 8_800_000 + N):
    others = compare.field_of(field, "final")
    n = len(others) + 2
    pols = [compare.regime_spec(spec, "sniper")] * 2 + [compare.regime_spec(o, "sniper") for o in others]
    st = compare._settings(g) | {"playing_ticks": 500, "snipe_prob": 1.0, "n_teams": n}
    r = engine.run_one({"map": compare._map(g, n), "settings": st, "policies": pols, "seed": g, "trace": True})
    rows = r["ticks"]
    me = [x for x in rows if x["team"] == 0]
    if not me:
        agg["no_store"].append(1)
        continue
    willing = sum(x["willing"] for x in me)
    sold = sum(x["sold"] for x in me)
    so = sum(1 for x in me if x["willing"] > 0 and x["sold"] < x["willing"])
    first = min(x["tick"] for x in me if x["sold"] > 0) if any(x["sold"] > 0 for x in me) else -1
    early_short = sum(x["willing"] - x["sold"] for x in me if x["tick"] <= 20)
    late_short = sum(x["willing"] - x["sold"] for x in me if x["tick"] > 20)
    rev = sum(x["sold"] * x["price"] for x in me)
    # rivals' sales-weighted price per tick in all ticks (any team != 0)
    riv = [x for x in rows if x["team"] != 0 and x["sold"] > 0]
    rp = sum(x["price"] * x["sold"] for x in riv) / max(1, sum(x["sold"] for x in riv))
    mp = rev / max(1, sold)
    last = [x for x in me if x["tick"] == max(y["tick"] for y in me)]
    agg["score"].append(r["scores"][0])
    agg["fulfil"].append(sold / max(1, willing))
    agg["stockout_ticks"].append(so / max(1, len(me)))
    agg["early_short_units"].append(early_short)
    agg["late_short_units"].append(late_short)
    agg["first_sale_tick"].append(first)
    agg["my_price"].append(mp)
    agg["rival_price"].append(rp)
    agg["rating_end"].append(statistics.mean(x["rating_after"] for x in last))
    agg["lost_rev_short"].append((early_short + late_short) * mp)
    agg["rev"].append(rev)
for k, v in agg.items():
    print(f"{k:20} mean {statistics.mean(v):12.3f}  median {statistics.median(v):12.3f}")
