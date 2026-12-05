"""Lean "Value bidder +" variants built from the GA ablation, paired vs the reference bot (ga.REF_BOT, Value bidder + by default) on fresh seeds.

  VB+        value_bidder_plus (VB + guard + buffer 0.05; the jump is live-only)
  L1         VB+ + robust length (prior 200) + first pick top 8 by customers + selection top x1.5
  L2 prudent L1 + cap gamma 1.5 + S2 margin 10 %            (keeps guard, buffer 0.05, cash rescue)
  L3 aggr.   L2 without guard / buffer 0.05, cash rescue off (= G1 without its zero-effect genes and without P3)
  L4         L2 + cash rescue off                          (guard + buffer 0.05 + no rescue)
  G1         the GA winner (reference)
  extra arms: "+X25" (rr_lambda 1) on L2 and L3 when x25=1
Run from bots/:  python ../docs/results/ga/lean.py [games] [x25 0|1]  -> docs/results/ga/lean.json
"""
import importlib.util, json, math, random, sys, time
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


def on(spec, **kw):
    return {**spec, "params": {**spec["params"], **kw}}


def arms(x25=False):
    plus = ga.rival("value_bidder_plus")
    l1 = on(plus, playing_ticks=0, prior_playing_ticks=200, first_pick_top=8, first_pick_fallback_rounds=10,
            select_top_mult=1.5, select_min_owned=1)
    l2 = on(l1, cap_rel_gamma=1.5, s2_min_margin=0.1, s2_frontload=True)
    l3 = on(l2, rating_guard_step=0, rating_guard_max=0, stock_buffer_frac=0.29971277193888446, cash_shrink_qty=False)
    l4 = on(l2, cash_shrink_qty=False)
    g1 = ga.spec(ga.repair(json.loads((HERE / "ga_final.json").read_text(encoding="utf-8"))["top"][0]["genome"]))
    out = [("VB+", plus), ("L1 = VB+ + robust + first pick + sel 1.5", l1), ("L2 prudent = L1 + cap 1.5 + S2 margin", l2),
           ("L3 aggressive = L2 - guard/buffer, rescue off", l3), ("L4 = L2 + rescue off", l4), ("G1 (GA winner)", g1)]
    if x25:
        out += [("L2 + X25", on(l2, rr_lambda=1.0)), ("L3 + X25", on(l3, rr_lambda=1.0))]
    return out


def main():
    ga.low_priority()
    games = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    x25 = len(sys.argv) > 2 and sys.argv[2] == "1"
    arm_list = arms(x25)
    specs = [ga.rival(ga.REF_BOT)] + [s for _, s in arm_list]
    res = {}
    with ProcessPoolExecutor(max_workers=12) as pool:
        for name, lengths in (("T=500", [500]), ("length mix 450-600", ga.LENGTHS)):
            t0 = time.time()
            tasks = [(g, random.Random(g).choice(lengths), specs) for g in range(10_000_000, 10_000_000 + games)]
            rows = list(pool.map(play, tasks, chunksize=4))
            res[name] = {an: val.summary(rows, k, 0) for k, (an, _) in enumerate(arm_list, start=1)}
            # p10 of the paired ratio (tail risk)
            for k, (an, _) in enumerate(arm_list, start=1):
                r = sorted(max(x[k][0], 1) / max(x[0][0], 1) for x in rows)
                res[name][an]["p10"] = round(r[len(r) // 10], 4)
            print(f"== {name} ({games} games, {time.time() - t0:.0f}s)", flush=True)
            for an, s in res[name].items():
                print(f"   {an:48} vs {ga.REF_BOT} x{s['x']:.3f} [{s['ci95'][0]:.3f}, {s['ci95'][1]:.3f}] better {s['better']:.0%} "
                      f"p10 {s['p10']:.3f} 0-store {s['zero_store_seats']}", flush=True)
    (HERE / "lean.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
