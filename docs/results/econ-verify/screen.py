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
    # C: liquidity (playing-side only: identical auctions)
    "no_shrink": {"cash_shrink_qty": False},
    "cashbuf0": {"cash_buffer": 0},
    "cashbuf8k": {"cash_buffer": 8000},
    "buf0": {"stock_buffer_frac": 0.0},
    "buf05": {"stock_buffer_frac": 0.05},
    "buf10": {"stock_buffer_frac": 0.1},
    "buf15": {"stock_buffer_frac": 0.15},
    "buf20": {"stock_buffer_frac": 0.2},
    "buf25": {"stock_buffer_frac": 0.25},
    "buf40": {"stock_buffer_frac": 0.4},
    "frontload_off": {"s2_frontload": False},
    "guard_off": {"rating_guard_step": 0},
    # bidding-layer ablations (full games: the auction changes)
    "no_firstpick": {"first_pick_top": 0},
    "no_opportunistic": {"opportunistic_cap": 0},
    "no_fallback_ratio": {"second_fallback_ratio": 0},
    "no_selection": {"select_top_mult": 0},
    "floor_only": {"floor_only_contested": True},
    "su_short8_t20": {"startup_short_d": 8, "startup_short_until": 20},
    "su_short8_t50": {"startup_short_d": 8, "startup_short_until": 50},
    "su_short8_always": {"startup_short_d": 8, "startup_short_always": True},
    "su_short12_always": {"startup_short_d": 12, "startup_short_always": True},
    "su_short20_always": {"startup_short_d": 20, "startup_short_always": True},
    "no_cancel_trick": {"use_cancel_trick": False},
    "su_reserve": {"startup_reserve": True},
    "su_short3": {"startup_short_d": 3},
    "su_both3": {"startup_reserve": True, "startup_short_d": 3},
    "su_short5": {"startup_short_d": 5},
    "su_both5": {"startup_reserve": True, "startup_short_d": 5},
    "su_short8": {"startup_short_d": 8},
    "su_both8": {"startup_reserve": True, "startup_short_d": 8},
    "su_short12": {"startup_short_d": 12},
    "su_both12": {"startup_reserve": True, "startup_short_d": 12},
    "noratio_sel1": {"second_fallback_ratio": 0, "select_top_mult": 1},
    "noratio_sel3": {"second_fallback_ratio": 0, "select_top_mult": 3},
    "noratio_fb4": {"second_fallback_ratio": 0, "second_fallback_rounds": 4},
    "noratio_fb12": {"second_fallback_ratio": 0, "second_fallback_rounds": 12},
    "reserve25k": {"reserve_cash": 25000},
    "reserve50k": {"reserve_cash": 50000},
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
            d = [x["cand"] - x["base"] for x in rows if (f == "all" or x["field"] == f) and x["base"] > 0]
            rng = random.Random(2); bm = sorted(st.mean(rng.choices(d, k=len(d))) for _ in range(1000))
            ev = dict(points=st.mean(d), ci=[bm[25], bm[975]], base_mean=st.mean(x["base"] for x in rows if f == "all" or x["field"] == f))
            res[f] = dict(ev=ev, n=len(r), median=st.median(r), mean=st.mean(r), ci=[lo, hi], p10=sorted(r)[len(r) // 10], win=sum(x > 1 for x in r) / len(r),
                          extra_zero=sum(x["cand_zero"] - x["base_zero"] for x in rows if f == "all" or x["field"] == f))
        out[name] = res
        a = res["all"]
        print(f"{name:17s} median {a['median']:.4f} [{a['ci'][0]:.4f},{a['ci'][1]:.4f}] mean {a['mean']:.4f} p10 {a['p10']:.3f} win {a['win']:.0%} zero {a['extra_zero']:+d} EV {a['ev']['points']:+,.0f} [{a['ev']['ci'][0]:+,.0f},{a['ev']['ci'][1]:+,.0f}] of {a['ev']['base_mean']:,.0f} | "
              + " ".join(f"{f}:{res[f]['median']:.4f}" for f in ["zoo", "self", "mix"]), flush=True)
    tag = f"{base_name}_{games}" + "".join(f"_{k}{v}" for k, v in (override or {}).items())
    (Path(__file__).parent / f"screen_{tag}_{'-'.join(names) if len(names) < 4 else 'all'}.json").write_text(json.dumps(out, indent=1))
