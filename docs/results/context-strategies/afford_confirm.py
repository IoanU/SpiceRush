"""Refine + confirm the auction reserve on VB-08 (fresh seeds, paired vs VB-07), every scenario of confirm.py.
Arms: reserve 15k / 20k / 25k / 30k, 20k + working capital 1 tick, 20k + premium band 1-6 (all on VB-08).
Run from bots/:  python ../docs/results/context-strategies/afford_confirm.py N M  -> afford_confirm.json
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
    "VB-08 as is (reserve 36k)": {},
    "reserve 30k": {"reserve_cash": 30000},
    "reserve 25k": {"reserve_cash": 25000},
    "reserve 20k": {"reserve_cash": 20000},
    "reserve 15k": {"reserve_cash": 15000},
    "reserve 20k + working capital 1 tick": {"reserve_cash": 20000, "a1_wc_ticks": 1.0},
    "reserve 20k + premium band 1-6": {"reserve_cash": 20000, "premium_band_lo": 1, "premium_band_hi": 6},
}


def play(args):
    return cf.play(args)


def main():
    ga.low_priority()
    n, mm = int(sys.argv[1]), int(sys.argv[2])
    ref = ga.rival(sc.BASE)
    base = ga.rival("value_bidder_startup")
    arms = [(a, {**base, "params": {**base["params"], **ov}}) for a, ov in ARMS.items()]
    specs = [ref] + [s for _, s in arms]
    scenarios = [("20/40, 500 ticks", "big", 500, 100000, n), ("12/24, 500 ticks", "small", 500, 100000, n),
                 ("20/40, 250 ticks", "big", 250, 100000, mm), ("20/40, 1000 ticks", "big", 1000, 100000, mm),
                 ("20/40, starting cash 40k", "big", 500, 40000, mm), ("self-play (8 copies)", "self", 500, 100000, mm),
                 ("cheap field", "cheap", 500, 100000, mm)]
    res = {"ref": sc.BASE, "base": "value_bidder_startup", "arms": ARMS, "results": {}}
    with ProcessPoolExecutor(max_workers=12) as pool:
        for k0, (name, field, T, cash, games) in enumerate(scenarios):
            t0 = time.time()
            seed0 = 17_000_000 + k0 * 100_000
            rows = list(pool.map(play, [(g, field, T, cash, specs) for g in range(seed0, seed0 + games)], chunksize=4))
            res["results"][name] = {a: sc.summary(rows, k) for k, (a, _) in enumerate(arms, start=1)}
            print(f"== {name} ({games} games, {time.time() - t0:.0f}s), vs VB-07", flush=True)
            for a, s in res["results"][name].items():
                print(f"   {a:40} x{s['x']:.3f} [{s['ci95'][0]:.3f}, {s['ci95'][1]:.3f}] better {s['better']:.0%} "
                      f"p10 {s['p10']:.3f} 0-store {s['zero_store']} (ref {s['ref_zero_store']})", flush=True)
    (HERE / "afford_confirm.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
