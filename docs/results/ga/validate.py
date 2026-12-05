"""Held-out check of the GA's best genomes (fresh seeds the GA never saw), paired as in ga.py.

For each of the top N genomes of ga_final.json (+ the seeds champion matei and length robust for context):
  vs value bidder and vs champion (the reference plays the 4 subject seats in the same game),
  at T = 500 (the announced length) and over the GA's length mix, and a length sweep 400 / 600 / 800.
Reports x the reference (geometric mean), the bootstrap 95 % CI, share of games better, 0-store seats.
Run from bots/:  python ../docs/results/ga/validate.py [top_n] [games]  -> docs/results/ga/validate.json
"""
import importlib.util, json, math, random, statistics, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
_s = importlib.util.spec_from_file_location("ga", str(Path(__file__).with_name("ga.py")))
ga = importlib.util.module_from_spec(_s)
_s.loader.exec_module(ga)
from learn import compare  # noqa: E402
from sim import engine  # noqa: E402


def play(args):
    g, T, specs = args
    m = engine.eval_kernel({"op": "generate_map", "seed": g, "players": 20, "stores_per_player": 2})
    st = compare._settings(g)
    st.update({"playing_ticks": T, "n_teams": 20, "auction": "SEQUENTIAL"})
    rng = random.Random(g)
    labels = ga.RIVALS + ["SUBJECT"] * ga.SUBJECTS
    rng.shuffle(labels)
    subj = [i for i, l in enumerate(labels) if l == "SUBJECT"]
    rivals = {l: ga.rival(l, T) for l in set(ga.RIVALS)}
    out = []
    for s in specs:
        r = engine.run_one({"map": m, "settings": st, "policies": [s if l == "SUBJECT" else rivals[l] for l in labels],
                            "seed": g})
        out.append((sum(r["scores"][i] for i in subj) / ga.SUBJECTS, sum(r["stores_won"][i] == 0 for i in subj)))
    return out


def summary(rows, k, ref):
    lr = [math.log(max(r[k][0], 1) / max(r[ref][0], 1)) for r in rows]
    rng = random.Random(1)
    boots = sorted(statistics.mean(rng.choices(lr, k=len(lr))) for _ in range(1000))
    return {"x": round(math.exp(statistics.mean(lr)), 4), "ci95": [round(math.exp(boots[25]), 4), round(math.exp(boots[975]), 4)],
            "better": round(sum(x > 0 for x in lr) / len(lr), 3),
            "zero_store_seats": sum(r[k][1] for r in rows), "ref_zero_store_seats": sum(r[ref][1] for r in rows)}


def main():
    ga.low_priority()
    top_n = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    games = int(sys.argv[2]) if len(sys.argv) > 2 else 1000
    final = json.loads((ga.OUT / "ga_final.json").read_text(encoding="utf-8"))
    cands = [(f"GA #{i + 1}", c["genome"]) for i, c in enumerate(final["top"][:top_n])]
    cands += [(n, ga.repair(ga.SEEDS[n])) for n in ("champion matei", "length robust (X24)")]
    specs = [ga.rival("value_bidder"), ga.rival("champion")] + [ga.spec(g) for _, g in cands]
    # references are re-specced per length inside play? value bidder / champion fix playing_ticks 500 themselves
    out = {"candidates": {n: g for n, g in cands}, "results": {}}
    scenarios = [("T=500", [500]), ("length mix 450-600", ga.LENGTHS), ("T=400", [400]), ("T=600", [600]),
                 ("T=800", [800])]
    with ProcessPoolExecutor(max_workers=12) as pool:
        for name, lengths in scenarios:
            n = games if name in ("T=500", "length mix 450-600") else games // 3
            t0 = time.time()
            tasks = [(g, random.Random(g).choice(lengths), specs) for g in range(7_000_000, 7_000_000 + n)]
            rows = list(pool.map(play, tasks, chunksize=4))
            res = {}
            for k, (cn, _) in enumerate(cands, start=2):
                res[cn] = {"vs value bidder": summary(rows, k, 0), "vs champion": summary(rows, k, 1)}
            res["value bidder"] = {"vs champion": summary(rows, 0, 1)}
            out["results"][name] = res
            print(f"== {name} ({n} games, {time.time() - t0:.0f}s)", flush=True)
            for cn, v in res.items():
                print(f"   {cn:24} " + "  ".join(f"{ref}: x{s['x']:.3f} [{s['ci95'][0]:.3f}, {s['ci95'][1]:.3f}] "
                                                 f"better {s['better']:.0%} 0-store {s['zero_store_seats']}"
                                                 for ref, s in v.items()), flush=True)
    (ga.OUT / "validate.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
