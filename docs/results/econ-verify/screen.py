"""Paired screening of economic variants vs a base bot (learn.compare, final shape, cap regime = ascending auction).
Economic params do not change bid caps, so the auction outcome is identical in both arms.
    uv run python ../docs/results/econ-verify/screen.py <games_per_field> <base: champion|value_bidder> [override-json] [variants...]
"""
import json, sys, os, random, statistics as st
from pathlib import Path
sys.path.insert(0, os.getcwd())
from learn import compare
ROOT = Path(__file__).resolve().parents[3]
CH = json.loads((ROOT / "workflow/champion.json").read_text())["params"]
def cand_file(name):
    d = json.loads((ROOT / f"workflow/candidates/{name}.json").read_text()); return {**CH, **d["params"]}
VARIANTS = {
    "guard": {"rating_guard_step": 1, "rating_guard_max": 8, "rating_guard_window": 5},
    "guard_supply": {"rating_guard_step": 1, "rating_guard_max": 8, "rating_guard_window": 5, "supply_at_set_price": True},
    "ration5": {"ration_cap_frac": 0.05},
    "volume": {"supply_at_set_price": True, "rating_guard_step": 1, "rating_guard_max": 8, "rating_guard_window": 5, "ration_cap_frac": 0.05},
    "disc10": {"price_discount_long": 10},
    "disc15": {"price_discount_long": 15},
    "amazon10_r40": {"price_discount_long": 10, "disc_max_rating": 4.0},
    "amazon15_r40": {"price_discount_long": 15, "disc_max_rating": 4.0},
    "amazon15_r45": {"price_discount_long": 15, "disc_max_rating": 4.5},
}
def ci(xs, reps=2000):
    rng = random.Random(1); meds = sorted(st.median(rng.choices(xs, k=len(xs))) for _ in range(reps))
    return meds[int(.025 * reps)], meds[int(.975 * reps)]
if __name__ == "__main__":
    games = int(sys.argv[1]); base_name = sys.argv[2]
    override = json.loads(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3].startswith("{") else None
    names = [a for a in sys.argv[3:] if not a.startswith("{")] or list(VARIANTS)
    base_p = CH if base_name == "champion" else cand_file(base_name)
    if override and "playing_ticks" in override: base_p = {**base_p}
    base = {"name": "auction_a1", "params": base_p}
    out = {}
    for name in names:
        cand = {"name": "auction_a1", "params": {**base_p, **VARIANTS[name]}}
        rows = compare.run(cand, base, games, ["zoo", "self", "mix"], max(1, (os.cpu_count() or 2) - 2), start=int(os.environ.get("START", 200000)), override=override, regime="cap")
        res = {}
        for f in ["zoo", "self", "mix", "all"]:
            r = [x["cand"] / x["base"] for x in rows if (f == "all" or x["field"] == f) and x["base"] > 0]
            lo, hi = ci(r)
            res[f] = dict(n=len(r), median=st.median(r), mean=st.mean(r), ci=[lo, hi], p10=sorted(r)[len(r) // 10], win=sum(x > 1 for x in r) / len(r),
                          extra_zero=sum(x["cand_zero"] - x["base_zero"] for x in rows if f == "all" or x["field"] == f))
        out[name] = res
        a = res["all"]
        print(f"{name:14s} all: median {a['median']:.4f} [{a['ci'][0]:.4f},{a['ci'][1]:.4f}] mean {a['mean']:.4f} p10 {a['p10']:.3f} win {a['win']:.0%} zero {a['extra_zero']:+d} | "
              + " ".join(f"{f}:{res[f]['median']:.4f}" for f in ["zoo", "self", "mix"]), flush=True)
    tag = f"{base_name}_{games}" + (f"_T{override['playing_ticks']}" if override and 'playing_ticks' in override else "")
    (Path(__file__).parent / f"screen_{tag}_{'-'.join(names) if len(names) < 4 else 'all'}.json").write_text(json.dumps(out, indent=1))
