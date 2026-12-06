"""Confirm the second-store targeting fix on VB-09 (fresh seeds, paired vs VB-09), every scenario of confirm.py.
Arms: fallback_best_only 2, second_fallback_rounds 4, both (all on VB-09).
Run from bots/:  python ../docs/results/context-strategies/target_confirm.py N M  -> target_confirm.json
"""
import importlib.util, json, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
HERE = Path(__file__).parent
_s = importlib.util.spec_from_file_location("confirm", str(HERE / "confirm.py"))
cf = importlib.util.module_from_spec(_s)
_s.loader.exec_module(cf)
ga, sc = cf.ga, cf.sc

ARMS = {
    "fallback best-only k=2": {"fallback_best_only": 2},
    "fallback 4 rounds": {"second_fallback_rounds": 4},
    "k=2 + fallback 4 rounds": {"fallback_best_only": 2, "second_fallback_rounds": 4},
}


def play(args):
    return cf.play(args)


def main():
    ga.low_priority()
    n, mm = int(sys.argv[1]), int(sys.argv[2])
    ref = ga.rival("value_bidder_afford")
    base = ref
    arms = [(a, {**base, "params": {**base["params"], **ov}}) for a, ov in ARMS.items()]
    specs = [ref] + [s for _, s in arms]
    scenarios = [("20/40, 500 ticks", "big", 500, 100000, n),
                 ("20/40, 250 ticks", "big", 250, 100000, mm), ("20/40, 1000 ticks", "big", 1000, 100000, mm),
                 ("20/40, starting cash 40k", "big", 500, 40000, mm), ("self-play (8 copies)", "self", 500, 100000, mm),
                 ("cheap field", "cheap", 500, 100000, mm)]
    res = {"ref": "value_bidder_afford", "base": "value_bidder_afford", "arms": ARMS, "results": {}}
    with ProcessPoolExecutor(max_workers=12) as pool:
        for k0, (name, field, T, cash, games) in enumerate(scenarios):
            t0 = time.time()
            seed0 = 19_000_000 + k0 * 100_000
            rows = list(pool.map(play, [(g, field, T, cash, specs) for g in range(seed0, seed0 + games)], chunksize=4))
            res["results"][name] = {a: sc.summary(rows, k) for k, (a, _) in enumerate(arms, start=1)}
            print(f"== {name} ({games} games, {time.time() - t0:.0f}s), vs VB-09", flush=True)
            for a, s in res["results"][name].items():
                print(f"   {a:40} x{s['x']:.3f} [{s['ci95'][0]:.3f}, {s['ci95'][1]:.3f}] better {s['better']:.0%} "
                      f"p10 {s['p10']:.3f} 0-store {s['zero_store']} (ref {s['ref_zero_store']})", flush=True)
    (HERE / "target_confirm.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
