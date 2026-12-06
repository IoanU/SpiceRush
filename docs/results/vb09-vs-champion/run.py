"""VB-09 (value_bidder_afford) vs the current champion (workflow/champion.json): 10,000 paired sim games, fresh seeds.
Same harness as docs/results/context-strategies/confirm.py (same fields; the reference here is the champion).
Run from bots/:  SPICESIM_LIB=... python ../docs/results/vb09-vs-champion/run.py WORKERS  -> results.json
"""
import importlib.util, json, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
HERE = Path(__file__).parent
CS = HERE.parent / "context-strategies"
_s = importlib.util.spec_from_file_location("confirm", str(CS / "confirm.py"))
cf = importlib.util.module_from_spec(_s)
_s.loader.exec_module(cf)
ga, sc = cf.ga, cf.sc

ARMS = ["value_bidder_afford", "value_bidder_plus_plus"]   # VB-09, VB-07 (context)
SCENARIOS = [("20/40, 500 ticks", "big", 500, 100000, 3000), ("12/24, 500 ticks", "small", 500, 100000, 2000),
             ("20/40, 300 ticks", "big", 300, 100000, 1000), ("20/40, 600 ticks", "big", 600, 100000, 1000),
             ("20/40, starting cash 40k", "big", 500, 40000, 1000), ("self-play (8 copies)", "self", 500, 100000, 1000),
             ("cheap field", "cheap", 500, 100000, 1000)]


def play(args):
    return cf.play(args)


def main():
    ga.low_priority()
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    specs = [ga.rival("champion")] + [ga.rival(a) for a in ARMS]
    res = {"ref": "champion", "arms": ARMS, "results": {}}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for k0, (name, field, T, cash, games) in enumerate(SCENARIOS):
            t0 = time.time()
            seed0 = 31_000_000 + k0 * 100_000
            rows = list(pool.map(play, [(g, field, T, cash, specs) for g in range(seed0, seed0 + games)], chunksize=4))
            res["results"][name] = {a: sc.summary(rows, k) for k, a in enumerate(ARMS, start=1)}
            print(f"== {name} ({games} games, {time.time() - t0:.0f}s), vs champion", flush=True)
            for a, s in res["results"][name].items():
                print(f"   {a:26} x{s['x']:.3f} [{s['ci95'][0]:.3f}, {s['ci95'][1]:.3f}] better {s['better']:.0%} "
                      f"p10 {s['p10']:.3f} 0-store {s['zero_store']} (champion {s['ref_zero_store']})", flush=True)
            (HERE / "results.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
