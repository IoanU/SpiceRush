"""HELD-OUT test of VB-09 vs the champion: nothing here was used to tune VB-09.
- Opponent fields the GA never saw: learn.compare's zoo / mix / smart18 / self, plus two "arms race" fields where the
  rivals are VB-09 itself or other high-paying value bidders (the trial logs: real winners pay 80-92k).
- Fresh seed range (50M+), never used by the GA, screens or confirmations.
- Hidden settings sampled from the prior (game length, demand, k, ...), not fixed at 500.
- Ascending-auction model: every bot behind the sniper wrapper (regime "sniper"); a slice in regime "mixed".
Run from bots/:  SPICESIM_LIB=... python ../docs/results/vb09-vs-champion/heldout.py WORKERS -> heldout.json
"""
import importlib.util, json, random, statistics, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
HERE = Path(__file__).parent
_s = importlib.util.spec_from_file_location("ga", str(HERE.parent / "ga" / "ga.py"))
ga = importlib.util.module_from_spec(_s)
_s.loader.exec_module(ga)
from learn import compare  # noqa: E402
from sim import engine  # noqa: E402

import os
CAND = os.environ.get("HELDOUT_CAND", "value_bidder_afford")
VB09, CHAMP = ga.rival(CAND), ga.rival("champion")
ARMS_RACE = {
    "clone16 (all rivals VB-09)": ["value_bidder_afford"] * 16,
    "high payers (VB-09/VB-07/value bidders)": ["value_bidder_afford"] * 6 + ["value_bidder_plus_plus"] * 4 +
        ["value_bidder"] * 2 + ["champion_matei"] * 2 + ["champion_colleagues"] * 2,
}


def arms_race(args):
    g, field, regime = args
    m = engine.eval_kernel({"op": "generate_map", "seed": g, "players": 20, "stores_per_player": 2})
    st = compare._settings(g)
    st.update({"n_teams": 20, "auction": "SEQUENTIAL", "max_stores_per_team": 2})
    labels = ARMS_RACE[field] + ["SUBJECT"] * 4
    random.Random(g).shuffle(labels)
    subj = [i for i, l in enumerate(labels) if l == "SUBJECT"]
    riv = {l: compare.regime_spec(ga.rival(l, st["playing_ticks"]), regime) for l in set(labels) if l != "SUBJECT"}
    out = []
    for s in (CHAMP, VB09):
        pols = [compare.regime_spec(s, regime) if l == "SUBJECT" else riv[l] for l in labels]
        r = engine.run_one({"map": m, "settings": st, "policies": pols, "seed": g})
        out.append((statistics.mean(r["scores"][i] for i in subj), sum(r["stores_won"][i] == 0 for i in subj)))
    return {"base": out[0][0], "cand": out[1][0], "base_zero": out[0][1], "cand_zero": out[1][1]}


def summ(ratios, zc=0, zb=0):
    ratios = sorted(ratios)
    n = len(ratios)
    gm = statistics.geometric_mean(ratios)
    rng = random.Random(1)
    boots = sorted(statistics.median(rng.choices(ratios, k=n)) for _ in range(400))
    return {"n": n, "median": statistics.median(ratios), "ci95_median": [boots[10], boots[389]], "geo_mean": gm,
            "better": sum(r > 1 for r in ratios) / n, "p10": ratios[n // 10], "worst": ratios[0],
            "zero_store_vb09": zc, "zero_store_champion": zb}


def show(name, s):
    print(f"   {name:44} n={s['n']:5d} median x{s['median']:.3f} [{s['ci95_median'][0]:.3f}, {s['ci95_median'][1]:.3f}] "
          f"geo x{s['geo_mean']:.3f} better {s['better']:.0%} p10 {s['p10']:.3f} worst {s['worst']:.3f} "
          f"0-store VB-09 {s['zero_store_vb09']} / champion {s['zero_store_champion']}", flush=True)


def main():
    ga.low_priority()
    w = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    res = {"cand": CAND, "base": "champion", "results": {}}
    plan = [("sniper", 1500, 50_000_000), ("mixed", 250, 51_000_000)]
    for regime, games, start in plan:
        t0 = time.time()
        rows = compare.run(VB09, CHAMP, games, ["zoo", "mix", "smart18", "self"], w, start=start, regime=regime)
        print(f"== compare fields, regime {regime} ({games} games each, {time.time() - t0:.0f}s)", flush=True)
        for f in ("zoo", "mix", "smart18", "self"):
            rr = [r for r in rows if r["field"] == f]
            s = summ([r["cand"] / r["base"] for r in rr if r["base"] > 0],
                     sum(r.get("cand_zero", 0) for r in rr), sum(r.get("base_zero", 0) for r in rr))
            res["results"][f"{f} / {regime}"] = s
            show(f"{f} / {regime}", s)
        (HERE / f"heldout_{CAND}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    with ProcessPoolExecutor(max_workers=w) as pool:
        for k, field in enumerate(ARMS_RACE):
            t0 = time.time()
            start = 52_000_000 + k * 100_000
            rows = list(pool.map(arms_race, [(g, field, "sniper") for g in range(start, start + 1500)], chunksize=4))
            s = summ([r["cand"] / r["base"] for r in rows if r["base"] > 0],
                     sum(r["cand_zero"] for r in rows), sum(r["base_zero"] for r in rows))
            res["results"][f"{field} / sniper"] = s
            print(f"== {field} ({time.time() - t0:.0f}s)", flush=True)
            show(field, s)
            (HERE / f"heldout_{CAND}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
