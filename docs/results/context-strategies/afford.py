"""Can the bot AFFORD the premium stores? Trial logs (games 2-5): team score tracks store quality (Spearman +0.71..+0.88)
and the winners pay 80-92k of the 100k start for their stores; our VB+ paid 11k in game 4 (max offer 44k on the best
store vs 66-85k winning prices). The sim prices top stores the same way (median 52-64k, p90 80k), so the earlier
portfolio bands failed because they only filtered WHICH stores to want while the cap stayed <= cash - 36k reserve -
working capital. Here: VB-08 with a smaller reserve / working capital, with and without a premium band, paired vs
VB-07 (the reference), fields 20/40 and 12/24 at 500 ticks.
Run from bots/:  python ../docs/results/context-strategies/afford.py N_BIG N_SMALL  -> afford.json
"""
import importlib.util, json, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
HERE = Path(__file__).parent
_s = importlib.util.spec_from_file_location("screen", str(HERE / "screen.py"))
sc = importlib.util.module_from_spec(_s)
_s.loader.exec_module(sc)
ga = sc.ga

VB08 = "value_bidder_startup"
ARMS = {
    "VB-08 as is": {},
    "reserve 20k": {"reserve_cash": 20000},
    "reserve 10k": {"reserve_cash": 10000},
    "reserve 5k": {"reserve_cash": 5000},
    "reserve 10k + working capital 1 tick": {"reserve_cash": 10000, "a1_wc_ticks": 1.0},
    "reserve 5k + no working capital": {"reserve_cash": 5000, "a1_wc_ticks": 0.0},
    "reserve 10k + premium band 1-4": {"reserve_cash": 10000, "premium_band_lo": 1, "premium_band_hi": 4},
    "reserve 10k + premium band 1-6": {"reserve_cash": 10000, "premium_band_lo": 1, "premium_band_hi": 6},
    "reserve 5k + wc 0 + premium band 1-4": {"reserve_cash": 5000, "a1_wc_ticks": 0.0, "premium_band_lo": 1,
                                             "premium_band_hi": 4},
    "reserve 10k + flatter cap (gamma 1)": {"reserve_cash": 10000, "cap_rel_gamma": 1.0},
}


def play(args):
    return sc.play(args)


def main():
    ga.low_priority()
    n_big, n_small = int(sys.argv[1]), int(sys.argv[2])
    ref = ga.rival(sc.BASE)          # VB-07
    base = ga.rival(VB08)
    arms = [(a, {**base, "params": {**base["params"], **ov}}) for a, ov in ARMS.items()]
    specs = [ref] + [s for _, s in arms]
    res = {"ref": sc.BASE, "base": VB08, "arms": ARMS, "results": {}}
    with ProcessPoolExecutor(max_workers=12) as pool:
        for field, n, seed0 in (("big", n_big, 16_000_000), ("small", n_small, 16_500_000)):
            if n <= 0:  # the competition is 20/40: run the 12/24 field only when asked for
                continue
            t0 = time.time()
            rows = list(pool.map(play, [(g, field, specs) for g in range(seed0, seed0 + n)], chunksize=4))
            res["results"][field] = {a: sc.summary(rows, k) for k, (a, _) in enumerate(arms, start=1)}
            print(f"== {field} field ({n} games, {time.time() - t0:.0f}s), vs VB-07", flush=True)
            for a, s in res["results"][field].items():
                print(f"   {a:42} x{s['x']:.3f} [{s['ci95'][0]:.3f}, {s['ci95'][1]:.3f}] better {s['better']:.0%} "
                      f"p10 {s['p10']:.3f} 0-store {s['zero_store']} (ref {s['ref_zero_store']})", flush=True)
    (HERE / "afford.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
