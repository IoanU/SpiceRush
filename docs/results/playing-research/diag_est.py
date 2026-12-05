"""Where does demand learning fail? (run from bots/)

Per game (final shape, T=500, field mix): champion seat recorded; compare its believed dpc/k over time
(explain) with the true hidden settings, and the paired score gain of the oracle (play_* = TRUE).
python diag_est.py [games] [start]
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
OUT = Path(tempfile.gettempdir()) / "spice_diag_est"
FIELD = "mix"


def one(g: int) -> dict:
    OUT.mkdir(exist_ok=True)
    others = compare.field_of(FIELD, "final")
    n = len(others) + 1
    m, st = compare._map(g, n), compare._settings(g)
    st["n_teams"] = n
    st["playing_ticks"] = 500
    import os
    base_p = {**CHAMP["params"], "playing_ticks": 500, **json.loads(os.environ.get("DIAG_EXTRA", "{}"))}
    oracle_p = {**base_p, "play_dpc": st["demand_per_customer"], "play_k": st["elasticity_k"],
                "play_penalty_pct": st["cancel_penalty_pct"], "explore_ticks": 0}
    path = OUT / f"g{g}.jsonl"
    rec = {"name": "record", "params": {"inner": CHAMP["strategy"], "path": str(path), "inner_params": base_p}}
    r0 = engine.run_one({"map": m, "settings": st, "policies": [rec] + others, "seed": g})
    r1 = engine.run_one({"map": m, "settings": st, "policies": [{"name": CHAMP["strategy"], "params": oracle_p}] + others,
                         "seed": g})
    ex = [json.loads(l) for l in path.read_text().splitlines()]
    ticks = [j for j in ex if j["type"] == "tick"]
    def at(t):
        return ticks[min(t, len(ticks) - 1)]["explain"] if ticks else {}
    return {"g": g, "gain": r1["scores"][0] / r0["scores"][0] if r0["scores"][0] > 0 else 1.0,
            "won": r0["stores_won"][0], "dpc": st["demand_per_customer"], "k": st["elasticity_k"],
            "pen": st["cancel_penalty_pct"],
            "est10": (round(at(10).get("dpc", 0), 3), round(at(10).get("k", 0), 3), int(at(10).get("demand_confident", 0))),
            "est50": (round(at(50).get("dpc", 0), 3), round(at(50).get("k", 0), 3), int(at(50).get("demand_confident", 0))),
            "est499": (round(at(499).get("dpc", 0), 3), round(at(499).get("k", 0), 3), int(at(499).get("demand_confident", 0)),
                       int(at(499).get("demand_obs", 0))),
            "pen_known": int(at(499).get("penalty_known", 0)), "pen_est": int(at(499).get("penalty_pct", 0))}


def main():
    games = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    start = int(sys.argv[2]) if len(sys.argv) > 2 else 120000
    with ProcessPoolExecutor(max_workers=10) as ex:
        rows = list(ex.map(one, range(start, start + games)))
    rows = [r for r in rows if r["won"] > 0]
    print("median gain", round(statistics.median(r["gain"] for r in rows), 4), "mean", round(statistics.mean(r["gain"] for r in rows), 4))
    def err(r, key):
        d, k = r[key][0], r[key][1]
        return abs(d - r["dpc"]) / r["dpc"] + abs(k - r["k"]) / r["k"]
    print("estimate error (rel dpc + rel k) at tick 10 / 50 / 499: median",
          [round(statistics.median(err(r, k) for r in rows), 3) for k in ("est10", "est50", "est499")])
    print("penalty known at end:", sum(r["pen_known"] for r in rows), "/", len(rows),
          " wrong:", sum(1 for r in rows if r["pen_known"] and r["pen_est"] != r["pen"]))
    print("top oracle gains:")
    for r in sorted(rows, key=lambda r: -r["gain"])[:12]:
        print(f"  g={r['g']} gain={r['gain']:.3f} true dpc={r['dpc']} k={r['k']} pen={r['pen']} | est t10={r['est10']} "
              f"t50={r['est50']} t499={r['est499']} pen_known={r['pen_known']} pen_est={r['pen_est']}")
    print("correlation hint: mean gain when final error > 0.1:",
          round(statistics.mean([r["gain"] for r in rows if err(r, "est499") > 0.1] or [0]), 4),
          "n=", sum(1 for r in rows if err(r, "est499") > 0.1))


if __name__ == "__main__":
    main()
