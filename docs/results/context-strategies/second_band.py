"""Second store: take a map top 5-10 store when it comes up (smaller bid) instead of any leftover in the last rounds.
VB-09 + band_rank_global + secondary_band_replaces_select + secondary band [lo, hi] (+ secondary_price_cap x start
cash), with or without the last-rounds fallback; paired vs VB-09. Competition settings only: 20/40, 500 ticks, 100k.
Fields: the GA field (best current bots), self-play (8 copies), cheap field. Also counts one-store seats.
Run from bots/:  python ../docs/results/context-strategies/second_band.py N M  -> second_band.json
"""
import importlib.util, json, math, random, statistics, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
HERE = Path(__file__).parent
_s = importlib.util.spec_from_file_location("confirm", str(HERE / "confirm.py"))
cf = importlib.util.module_from_spec(_s)
_s.loader.exec_module(cf)
ga, sc = cf.ga, cf.sc
from learn import compare  # noqa: E402
from sim import engine  # noqa: E402

BASE = "value_bidder_afford"  # VB-09
BAND = {"band_rank_global": True, "secondary_band_replaces_select": True}
ARMS = {
    "top 5-10, no extra cap": {**BAND, "secondary_band_lo": 5, "secondary_band_hi": 10},
    "top 5-10, cap 15% of start": {**BAND, "secondary_band_lo": 5, "secondary_band_hi": 10, "secondary_price_cap": 0.15},
    "top 5-10, cap 25%": {**BAND, "secondary_band_lo": 5, "secondary_band_hi": 10, "secondary_price_cap": 0.25},
    "top 5-10, cap 35%": {**BAND, "secondary_band_lo": 5, "secondary_band_hi": 10, "secondary_price_cap": 0.35},
    "top 5-10, cap 25%, no last-rounds fallback": {**BAND, "secondary_band_lo": 5, "secondary_band_hi": 10,
                                                   "secondary_price_cap": 0.25, "second_fallback_rounds": 0},
    "top 3-10, cap 25%": {**BAND, "secondary_band_lo": 3, "secondary_band_hi": 10, "secondary_price_cap": 0.25},
    "top 5-12, cap 25%": {**BAND, "secondary_band_lo": 5, "secondary_band_hi": 12, "secondary_price_cap": 0.25},
}


def play(args):
    g, field, specs = args
    players, rivals_l, n_subj = cf.FIELDS[field]
    m = engine.eval_kernel({"op": "generate_map", "seed": g, "players": players, "stores_per_player": 2})
    st = compare._settings(g)
    st.update({"playing_ticks": 500, "n_teams": players, "auction": "SEQUENTIAL", "starting_cash": 100000})
    labels = list(rivals_l) + ["SUBJECT"] * n_subj
    random.Random(g).shuffle(labels)
    subj = [i for i, l in enumerate(labels) if l == "SUBJECT"]
    rivals = {l: ga.rival(l, 500) for l in set(rivals_l) if l != "SELF"}
    out = []
    for s in specs:
        r = engine.run_one({"map": m, "settings": st, "seed": g,
                            "policies": [s if l in ("SUBJECT", "SELF") else rivals[l] for l in labels]})
        out.append((statistics.mean(r["scores"][i] for i in subj), sum(r["stores_won"][i] == 0 for i in subj),
                    sum(r["stores_won"][i] == 1 for i in subj)))
    return out


def main():
    ga.low_priority()
    n, mm = int(sys.argv[1]), int(sys.argv[2])
    base = ga.rival(BASE)
    arms = [(a, {**base, "params": {**base["params"], **ov}}) for a, ov in ARMS.items()]
    specs = [base] + [s for _, s in arms]
    res = {"ref": BASE, "arms": ARMS, "results": {}}
    with ProcessPoolExecutor(max_workers=12) as pool:
        for k0, (name, field, games) in enumerate((("best current bots (GA field)", "big", n),
                                                    ("self-play (8 copies)", "self", mm), ("cheap field", "cheap", mm))):
            t0 = time.time()
            seed0 = 20_000_000 + k0 * 100_000
            rows = list(pool.map(play, [(g, field, specs) for g in range(seed0, seed0 + games)], chunksize=4))
            res["results"][name] = {}
            for k, (a, _) in enumerate(arms, start=1):
                s = sc.summary(rows, k)
                s["one_store"] = sum(r[k][2] for r in rows)
                s["ref_one_store"] = sum(r[0][2] for r in rows)
                res["results"][name][a] = s
            print(f"== {name} ({games} games, {time.time() - t0:.0f}s), vs VB-09", flush=True)
            for a, s in res["results"][name].items():
                print(f"   {a:44} x{s['x']:.3f} [{s['ci95'][0]:.3f}, {s['ci95'][1]:.3f}] better {s['better']:.0%} "
                      f"p10 {s['p10']:.3f} 1-store {s['one_store']} (ref {s['ref_one_store']}) 0-store {s['zero_store']}",
                      flush=True)
    (HERE / "second_band.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
