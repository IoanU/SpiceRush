"""Ablation of the GA winner (G1 = ga_final.json top[0]) against the value bidder, on fresh seeds.

Arms (all paired with the value bidder in the same 4 subject seats, same game; field as in ga.py):
  G1                     the GA winner
  G1 - <gene>            G1 with one gene put back to the value bidder's option (leave-one-out: what the gene adds
                         inside the combination)
  VB + <gene>            the value bidder with only that gene of G1 (does the gene help on its own?)
  G1 + matei playing     G1 + rating guard (step 1, max 8, window 5) + stock buffer 0.05 (branch matei, econ-verify)
  VB + matei playing     the same on the value bidder (econ-verify claims +2.2 % mean)
Scenarios: T=500 (the announced length) and the GA's length mix 450-600, GAMES each.
Run from bots/:  python ../docs/results/ga/ablation.py [games]  -> docs/results/ga/ablation.json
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
def play(args):  # module-level wrapper: the worker processes must be able to pickle the task function
    return val.play(args)


MATEI_PLAY = {"rating_guard_step": 1, "rating_guard_max": 8, "rating_guard_window": 5, "stock_buffer_frac": 0.05}


def arms():
    g1 = ga.repair(json.loads((HERE / "ga_final.json").read_text(encoding="utf-8"))["top"][0]["genome"])
    vb = ga.repair(ga.SEEDS["value bidder"])
    diffs = [n for n in ga.NAMES if g1[n] != vb[n]]
    out = [("G1", ga.spec(g1))]
    for n in diffs:
        out.append((f"G1 - {n} ({g1[n]} -> {vb[n]})", ga.spec(ga.repair({**g1, n: vb[n]}))))
    for n in diffs:
        out.append((f"VB + {n} ({g1[n]})", ga.spec(ga.repair({**vb, n: g1[n]}))))
    for name, g in (("G1 + matei playing (guard, buffer 0.05)", g1), ("VB + matei playing (guard, buffer 0.05)", vb)):
        s = ga.spec(g)
        out.append((name, {**s, "params": {**s["params"], **MATEI_PLAY}}))
    return g1, vb, diffs, out


def main():
    ga.low_priority()
    games = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    g1, vb, diffs, arm_list = arms()
    specs = [ga.rival(ga.REF_BOT)] + [s for _, s in arm_list]
    res = {"G1": g1, "diffs_vs_value_bidder": diffs, "scenarios": {}}
    with ProcessPoolExecutor(max_workers=12) as pool:
        for name, lengths in (("T=500", [500]), ("length mix 450-600", ga.LENGTHS)):
            t0 = time.time()
            tasks = [(g, random.Random(g).choice(lengths), specs) for g in range(8_000_000, 8_000_000 + games)]
            rows = list(pool.map(play, tasks, chunksize=4))
            sc = {}
            g1_lr = [math.log(max(r[1][0], 1) / max(r[0][0], 1)) for r in rows]
            for k, (an, _) in enumerate(arm_list, start=1):
                s = val.summary(rows, k, 0)
                lr = [math.log(max(r[k][0], 1) / max(r[0][0], 1)) for r in rows]
                if an.startswith("G1 - "):  # what the gene adds inside G1: G1 vs G1 without it
                    s["gene_adds_in_G1"] = round(math.exp(statistics.mean(a - b for a, b in zip(g1_lr, lr))), 4)
                sc[an] = s
            res["scenarios"][name] = sc
            print(f"== {name} ({games} games, {time.time() - t0:.0f}s)", flush=True)
            for an, s in sc.items():
                extra = f"  gene adds in G1 x{s['gene_adds_in_G1']:.3f}" if "gene_adds_in_G1" in s else ""
                print(f"   {an:72} vs {ga.REF_BOT} x{s['x']:.3f} [{s['ci95'][0]:.3f}, {s['ci95'][1]:.3f}] "
                      f"better {s['better']:.0%} 0-store {s['zero_store_seats']}{extra}", flush=True)
    (HERE / "ablation.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
