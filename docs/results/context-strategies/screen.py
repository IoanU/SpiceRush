"""Screening of docs/research/PLAN_STRATEGII_GA.md families on Value bidder ++ (VB-07), paired, fresh seeds.

Every variant = VB++ params + an overlay; the reference is VB++ itself in the same seats of the same game.
Fields:  big   = 20 teams / 40 stores (competition shape), 4 subject seats + 16 rivals (ga.py field)
         small = 12 teams / 24 stores (the recent 12-team run), 2 subject seats + 10 rivals
Length 500 ticks (the announced length). Metric: x VB++ (geometric mean of paired score ratios), CI, better %, p10,
zero-store seats. Not testable here: live bid timing (L2) - the sim's auction clears at the runner-up's cap + 1.
Run from bots/:  python ../docs/results/context-strategies/screen.py GAMES_BIG GAMES_SMALL [family,...]
Writes docs/results/context-strategies/screen_<families>.json
"""
import importlib.util, json, math, random, statistics, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
HERE = Path(__file__).parent
GA = HERE.parent / "ga"


def _load(name):
    s = importlib.util.spec_from_file_location(name, str(GA / f"{name}.py"))
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


ga = _load("ga")
from learn import compare  # noqa: E402
from sim import engine  # noqa: E402

BASE = "value_bidder_plus_plus"
FAMILIES = {
    "L1 startup": {
        "startup reserve": {"startup_reserve": True},
        "startup short 5": {"startup_short_d": 5},
        "startup short 8": {"startup_short_d": 8},
        "reserve + short 8": {"startup_reserve": True, "startup_short_d": 8},
        "reserve + short 12": {"startup_reserve": True, "startup_short_d": 12},
    },
    "L3 portfolio": {
        "premium 1-4 + cheap 7-10 (cap 15%)": {"premium_band_lo": 1, "premium_band_hi": 4, "secondary_band_lo": 7,
                                              "secondary_band_hi": 10, "secondary_price_cap": 0.15},
        "premium 2-4 + cheap 7-10 (cap 15%)": {"premium_band_lo": 2, "premium_band_hi": 4, "secondary_band_lo": 7,
                                              "secondary_band_hi": 10, "secondary_price_cap": 0.15},
        "one premium (1 store)": {"max_stores_wanted": 1},
        "two medium (ranks 5-12)": {"premium_band_lo": 5, "premium_band_hi": 12, "secondary_band_lo": 5,
                                    "secondary_band_hi": 12},
        "premium budget 70%": {"premium_budget_share": 0.7},
        "second store cap 15%": {"secondary_price_cap": 0.15},
        "second store cap 25%": {"secondary_price_cap": 0.25},
    },
    "L4 rating": {
        "rating target 4.5": {"rr_ceiling": 4.5},
        "rating target 4.9": {"rr_ceiling": 4.9},
        "acquire stronger (rr_lambda 2)": {"rr_lambda": 2.0},
        "push zone average (rr_push 0.5)": {"rr_push": 0.5},
        "DEFEND off (no rating guard)": {"rating_guard_step": 0, "rating_guard_max": 0},
        "endgame run-down 10 ticks": {"eg_ticks": 10},
    },
    "supply": {
        "stock buffer 0.05": {"stock_buffer_frac": 0.05},
        "stock buffer 0.15": {"stock_buffer_frac": 0.15},
        "supply at the set price": {"supply_at_set_price": True},
    },
}
FIELD = {
    "big": (20, ga.RIVALS, ga.SUBJECTS),
    "small": (12, ["value_bidder_plus", "champion", "champion_matei", "length_robust", "value_bidder", "baseline",
                   "baseline", "zoo_aggressive", "bid_live3", "after_bid"], 2),
}


def play(args):
    g, field, specs = args
    players, rivals_l, n_subj = FIELD[field]
    m = engine.eval_kernel({"op": "generate_map", "seed": g, "players": players, "stores_per_player": 2})
    st = compare._settings(g)
    st.update({"playing_ticks": 500, "n_teams": players, "auction": "SEQUENTIAL"})
    labels = list(rivals_l) + ["SUBJECT"] * n_subj
    random.Random(g).shuffle(labels)
    subj = [i for i, l in enumerate(labels) if l == "SUBJECT"]
    rivals = {l: ga.rival(l, 500) for l in set(rivals_l)}
    out = []
    for s in specs:
        r = engine.run_one({"map": m, "settings": st, "policies": [s if l == "SUBJECT" else rivals[l] for l in labels],
                            "seed": g})
        out.append((statistics.mean(r["scores"][i] for i in subj), sum(r["stores_won"][i] == 0 for i in subj)))
    return out


def summary(rows, k):
    lr = [math.log(max(r[k][0], 1) / max(r[0][0], 1)) for r in rows]
    rng = random.Random(1)
    boots = sorted(statistics.mean(rng.choices(lr, k=len(lr))) for _ in range(1000))
    ratios = sorted(math.exp(x) for x in lr)
    return {"x": round(math.exp(statistics.mean(lr)), 4), "ci95": [round(math.exp(boots[25]), 4), round(math.exp(boots[975]), 4)],
            "better": round(sum(x > 0 for x in lr) / len(lr), 3), "p10": round(ratios[len(ratios) // 10], 4),
            "zero_store": sum(r[k][1] for r in rows), "ref_zero_store": sum(r[0][1] for r in rows), "games": len(rows)}


def main():
    ga.low_priority()
    n_big, n_small = int(sys.argv[1]), int(sys.argv[2])
    fams = sys.argv[3].split(",") if len(sys.argv) > 3 else list(FAMILIES)
    base = ga.rival(BASE)
    arms = [(f"{f} | {v}", {**base, "params": {**base["params"], **ov}}) for f in fams for v, ov in FAMILIES[f].items()]
    specs = [base] + [s for _, s in arms]
    res = {"base": BASE, "arms": {a: s["params"] for a, s in arms}, "results": {}}
    with ProcessPoolExecutor(max_workers=12) as pool:
        for field, n, seed0 in (("big", n_big, 13_000_000), ("small", n_small, 13_500_000)):
            if n <= 0:
                continue
            t0 = time.time()
            rows = list(pool.map(play, [(g, field, specs) for g in range(seed0, seed0 + n)], chunksize=4))
            res["results"][field] = {a: summary(rows, k) for k, (a, _) in enumerate(arms, start=1)}
            print(f"== {field} field ({n} games, {time.time() - t0:.0f}s)", flush=True)
            for a, s in res["results"][field].items():
                print(f"   {a:58} x{s['x']:.3f} [{s['ci95'][0]:.3f}, {s['ci95'][1]:.3f}] better {s['better']:.0%} "
                      f"p10 {s['p10']:.3f} 0-store {s['zero_store']} (ref {s['ref_zero_store']})", flush=True)
    tag = "_".join(f.split()[0] for f in fams)
    (HERE / f"screen_{tag}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
