"""Catalog bots (workflow/candidates ids) paired vs the reference bot (ga.REF_BOT, Value bidder + by default) on fresh seeds, field as in ga.py.
Run from bots/:  python ../docs/results/ga/cands.py games id1,id2,...  -> docs/results/ga/cands_<ids>.json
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


def play(args):
    return val.play(args)


def main():
    ga.low_priority()
    games = int(sys.argv[1])
    ids = sys.argv[2].split(",")
    specs = [ga.rival(ga.REF_BOT)] + [ga.rival(i) for i in ids]
    res = {}
    with ProcessPoolExecutor(max_workers=12) as pool:
        for name, lengths in (("T=500", [500]), ("length mix 450-600", ga.LENGTHS)):
            t0 = time.time()
            tasks = [(g, random.Random(g).choice(lengths), specs) for g in range(11_000_000, 11_000_000 + games)]
            rows = list(pool.map(play, tasks, chunksize=4))
            res[name] = {}
            for k, i in enumerate(ids, start=1):
                s = val.summary(rows, k, 0)
                r = sorted(max(x[k][0], 1) / max(x[0][0], 1) for x in rows)
                s["p10"] = round(r[len(r) // 10], 4)
                res[name][i] = s
            print(f"== {name} ({games} games, {time.time() - t0:.0f}s)", flush=True)
            for i, s in res[name].items():
                print(f"   {i:28} vs {ga.REF_BOT} x{s['x']:.3f} [{s['ci95'][0]:.3f}, {s['ci95'][1]:.3f}] better {s['better']:.0%} "
                      f"p10 {s['p10']:.3f} 0-store {s['zero_store_seats']}", flush=True)
    (HERE / f"cands_{'_'.join(ids)}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
