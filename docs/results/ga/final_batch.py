"""Short final batch on Value bidder L4 + X25 (paired vs the reference bot (ga.REF_BOT, Value bidder + by default), fresh seeds).

Part 1, combinations (T=500, N games, the GA field): L4+X25 with buffer 0.02 / second fallback 4 rounds /
rating guard off / P3 pricing instead of X25 / haircut 0.3.
Part 2, robustness (M games per scenario): L4+X25 and VB+ at T=250/400/800/1000 (GA field), and at T=500 in two
other fields: "copies" (8 copies of L4+X25 among the rivals) and "cheap" (baseline + zoo bots only).
Run from bots/:  python ../docs/results/ga/final_batch.py [N] [M]  -> docs/results/ga/final_batch.json
"""
import importlib.util, json, random, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
HERE = Path(__file__).parent


def _load(name):
    s = importlib.util.spec_from_file_location(name, str(HERE / f"{name}.py"))
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


ga = _load("ga")
val = _load("validate")
from learn import compare  # noqa: E402
from sim import engine  # noqa: E402

BEST = "value_bidder_l4_x25"
FIELDS = {
    "ga": ga.RIVALS,
    "copies": [BEST] * 8 + ["value_bidder"] * 2 + ["champion"] * 2 + ["champion_matei"] * 2 + ["baseline"] * 2,
    "cheap": ["baseline"] * 6 + ["zoo_aggressive"] * 4 + ["zoo_passive", "zoo_passive", "zoo_undercut", "zoo_undercut",
                                                         "zoo_premium", "zoo_premium"],
}


def play(args):
    g, T, field, specs = args
    m = engine.eval_kernel({"op": "generate_map", "seed": g, "players": 20, "stores_per_player": 2})
    st = compare._settings(g)
    st.update({"playing_ticks": T, "n_teams": 20, "auction": "SEQUENTIAL"})
    rng = random.Random(g)
    labels = FIELDS[field] + ["SUBJECT"] * ga.SUBJECTS
    rng.shuffle(labels)
    subj = [i for i, l in enumerate(labels) if l == "SUBJECT"]
    rivals = {l: ga.rival(l, T) for l in set(FIELDS[field])}
    out = []
    for s in specs:
        r = engine.run_one({"map": m, "settings": st, "policies": [s if l == "SUBJECT" else rivals[l] for l in labels],
                            "seed": g})
        out.append((sum(r["scores"][i] for i in subj) / ga.SUBJECTS, sum(r["stores_won"][i] == 0 for i in subj)))
    return out


def on(spec, **kw):
    return {**spec, "params": {**spec["params"], **kw}}


def run(pool, name, games, T, field, arm_list, seed0, res):
    specs = [ga.rival(ga.REF_BOT)] + [s for _, s in arm_list]
    t0 = time.time()
    rows = list(pool.map(play, [(g, T, field, specs) for g in range(seed0, seed0 + games)], chunksize=4))
    res[name] = {}
    for k, (an, _) in enumerate(arm_list, start=1):
        s = val.summary(rows, k, 0)
        r = sorted(max(x[k][0], 1) / max(x[0][0], 1) for x in rows)
        s["p10"] = round(r[len(r) // 10], 4)
        res[name][an] = s
    print(f"== {name} ({games} games, {time.time() - t0:.0f}s)", flush=True)
    for an, s in res[name].items():
        print(f"   {an:34} vs {ga.REF_BOT} x{s['x']:.3f} [{s['ci95'][0]:.3f}, {s['ci95'][1]:.3f}] better {s['better']:.0%} "
              f"p10 {s['p10']:.3f} 0-store {s['zero_store_seats']}", flush=True)


def main():
    ga.low_priority()
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 400
    m = int(sys.argv[2]) if len(sys.argv) > 2 else 200
    best = ga.rival(BEST)
    combos = [("L4+X25", best), ("buffer 0.02", on(best, stock_buffer_frac=0.02)),
              ("second fallback 4 rounds", on(best, second_fallback_rounds=4)),
              ("rating guard off", on(best, rating_guard_step=0, rating_guard_max=0)),
              ("P3 instead of X25", {**on(best, rr_lambda=0.0, p3_enabled=True, p3_thompson=False), "name": "pricing_p3"}),
              ("haircut 0.3", on(best, a1_haircut=0.3))]
    robust = [("L4+X25", best), ("VB+", ga.rival("value_bidder_plus"))]
    res = {}
    with ProcessPoolExecutor(max_workers=12) as pool:
        run(pool, "combinations, T=500", n, 500, "ga", combos, 12_000_000, res)
        for T in (250, 400, 800, 1000):
            run(pool, f"robustness T={T}", m, T, "ga", robust, 12_100_000 + T, res)
        run(pool, "robustness: field with 8 copies of L4+X25", m, 500, "copies", robust, 12_200_000, res)
        run(pool, "robustness: cheap field (baseline + zoo)", m, 500, "cheap", robust, 12_300_000, res)
    (HERE / "final_batch.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
