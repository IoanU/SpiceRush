"""Value bidder + (guard, buffer 0.05; the jump is live-only) and X25 (rr_lambda rating race) on top, paired vs the
value bidder on fresh seeds (field as in ga.py). Decides whether X25 joins "Value bidder +".
Run from bots/:  python ../docs/results/ga/vb_plus.py [games]  -> docs/results/ga/vb_plus.json
"""
import importlib.util, json, math, random, statistics, sys, time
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


def arms():
    vb = ga.rival("value_bidder")
    plus = ga.rival("value_bidder_plus")

    def on(spec, **kw):
        return {**spec, "params": {**spec["params"], **kw}}
    return [
        ("VB + (guard, buffer 0.05)", plus),
        ("VB + + X25 (rr_lambda 1)", on(plus, rr_lambda=1.0)),
        ("VB + X25 as X (rr_lambda 1, buffer 0.02)", on(vb, rr_lambda=1.0, stock_buffer_frac=0.02)),
        ("VB + guard + X25, buffer 0.02", on(plus, rr_lambda=1.0, stock_buffer_frac=0.02)),
    ]


def main():
    ga.low_priority()
    games = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    arm_list = arms()
    specs = [ga.rival("value_bidder")] + [s for _, s in arm_list]
    res = {}
    with ProcessPoolExecutor(max_workers=12) as pool:
        for name, lengths in (("T=500", [500]), ("length mix 450-600", ga.LENGTHS)):
            t0 = time.time()
            tasks = [(g, random.Random(g).choice(lengths), specs) for g in range(9_000_000, 9_000_000 + games)]
            rows = list(pool.map(play, tasks, chunksize=4))
            res[name] = {an: val.summary(rows, k, 0) for k, (an, _) in enumerate(arm_list, start=1)}
            print(f"== {name} ({games} games, {time.time() - t0:.0f}s)", flush=True)
            for an, s in res[name].items():
                print(f"   {an:45} vs VB x{s['x']:.3f} [{s['ci95'][0]:.3f}, {s['ci95'][1]:.3f}] better {s['better']:.0%} "
                      f"0-store {s['zero_store_seats']}", flush=True)
    (HERE / "vb_plus.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
