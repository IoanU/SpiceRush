"""Does VB-09 bid on the right stores? Fixes from the trial-log replay (Game 3/4), paired vs VB-09 itself.
  fallback_best_only k: in the second-store fallback window only the best (k=1) / top-2 remaining stores
  second_fallback_rounds 4 (was 8)
  cap_potential_mix w: the relative cap blends the customer-potential ratio (revenue tracks it in the logs)
Run from bots/:  python ../docs/results/context-strategies/target_fix.py N M  -> target_fix.json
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

BASE = "value_bidder_afford"  # VB-09
ARMS = {
    "fallback best-only (k=1)": {"fallback_best_only": 1},
    "fallback best-only (k=2)": {"fallback_best_only": 2},
    "fallback 4 rounds": {"second_fallback_rounds": 4},
    "cap potential mix 0.5": {"cap_potential_mix": 0.5},
    "cap potential mix 1.0": {"cap_potential_mix": 1.0},
    "best-only k=1 + mix 0.5": {"fallback_best_only": 1, "cap_potential_mix": 0.5},
    "best-only k=1 + mix 1.0": {"fallback_best_only": 1, "cap_potential_mix": 1.0},
}


def play(args):
    return cf.play(args)


def main():
    ga.low_priority()
    n, mm = int(sys.argv[1]), int(sys.argv[2])
    base = ga.rival(BASE)
    arms = [(a, {**base, "params": {**base["params"], **ov}}) for a, ov in ARMS.items()]
    specs = [base] + [s for _, s in arms]
    scenarios = [("20/40, 500 ticks", "big", 500, 100000, n), ("12/24, 500 ticks", "small", 500, 100000, n),
                 ("self-play (8 copies)", "self", 500, 100000, mm), ("cheap field", "cheap", 500, 100000, mm)]
    res = {"ref": BASE, "arms": ARMS, "results": {}}
    with ProcessPoolExecutor(max_workers=12) as pool:
        for k0, (name, field, T, cash, games) in enumerate(scenarios):
            t0 = time.time()
            seed0 = 18_000_000 + k0 * 100_000
            rows = list(pool.map(play, [(g, field, T, cash, specs) for g in range(seed0, seed0 + games)], chunksize=4))
            res["results"][name] = {a: sc.summary(rows, k) for k, (a, _) in enumerate(arms, start=1)}
            print(f"== {name} ({games} games, {time.time() - t0:.0f}s), vs VB-09", flush=True)
            for a, s in res["results"][name].items():
                print(f"   {a:30} x{s['x']:.3f} [{s['ci95'][0]:.3f}, {s['ci95'][1]:.3f}] better {s['better']:.0%} "
                      f"p10 {s['p10']:.3f} 0-store {s['zero_store']} (ref {s['ref_zero_store']})", flush=True)
    (HERE / "target_fix.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
