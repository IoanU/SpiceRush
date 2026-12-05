"""Confirmation (plan L6-L7) of the screening survivors on Value bidder ++ (VB-07), fresh seeds, paired vs VB++.

Arms: startup reserve + short contracts 12 (best of L1), + rating target 4.9, neighbour reserve + short 16, and the
ablations short 12 only / reserve only. Scenarios: 20 teams / 40 stores and 12 / 24 at 500 ticks (main, N games),
then robustness (M games): 250 and 1000 ticks, starting cash 40k, self-play (8 rival seats play the arm itself;
VB++ in the reference run), cheap field (baseline + zoo only).
Run from bots/:  python ../docs/results/context-strategies/confirm.py N M  -> docs/results/context-strategies/confirm.json
"""
import importlib.util, json, random, statistics, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
HERE = Path(__file__).parent
_s = importlib.util.spec_from_file_location("screen", str(HERE / "screen.py"))
sc = importlib.util.module_from_spec(_s)
_s.loader.exec_module(sc)
ga = sc.ga
from learn import compare  # noqa: E402
from sim import engine  # noqa: E402

ARMS = {
    "reserve + short 12": {"startup_reserve": True, "startup_short_d": 12},
    "reserve + short 12 + rating target 4.9": {"startup_reserve": True, "startup_short_d": 12, "rr_ceiling": 4.9},
    "reserve + short 16": {"startup_reserve": True, "startup_short_d": 16},
    "short 12 only (ablation)": {"startup_short_d": 12},
    "reserve only (ablation)": {"startup_reserve": True},
}
FIELDS = {
    "big": (20, ga.RIVALS, ga.SUBJECTS),
    "small": sc.FIELD["small"],
    "self": (20, ["SELF"] * 8 + ["value_bidder_plus", "value_bidder_plus", "champion", "champion_matei", "baseline",
                                 "baseline", "zoo_aggressive", "bid_live3"], ga.SUBJECTS),
    "cheap": (20, ["baseline"] * 6 + ["zoo_aggressive"] * 4 + ["zoo_passive", "zoo_passive", "zoo_undercut",
                                                               "zoo_undercut", "zoo_premium", "zoo_premium"], ga.SUBJECTS),
}


def play(args):
    g, field, T, cash, specs = args
    players, rivals_l, n_subj = FIELDS[field]
    m = engine.eval_kernel({"op": "generate_map", "seed": g, "players": players, "stores_per_player": 2})
    st = compare._settings(g)
    st.update({"playing_ticks": T, "n_teams": players, "auction": "SEQUENTIAL", "starting_cash": cash})
    labels = list(rivals_l) + ["SUBJECT"] * n_subj
    random.Random(g).shuffle(labels)
    subj = [i for i, l in enumerate(labels) if l == "SUBJECT"]
    rivals = {l: ga.rival(l, T) for l in set(rivals_l) if l != "SELF"}
    out = []
    for s in specs:
        pols = [s if l in ("SUBJECT", "SELF") else rivals[l] for l in labels]
        r = engine.run_one({"map": m, "settings": st, "policies": pols, "seed": g})
        out.append((statistics.mean(r["scores"][i] for i in subj), sum(r["stores_won"][i] == 0 for i in subj)))
    return out


def main():
    ga.low_priority()
    n, mm = int(sys.argv[1]), int(sys.argv[2])
    base = ga.rival(sc.BASE)
    arms = [(a, {**base, "params": {**base["params"], **ov}}) for a, ov in ARMS.items()]
    specs = [base] + [s for _, s in arms]
    scenarios = [("20/40, 500 ticks", "big", 500, 100000, n), ("12/24, 500 ticks", "small", 500, 100000, n),
                 ("20/40, 250 ticks", "big", 250, 100000, mm), ("20/40, 1000 ticks", "big", 1000, 100000, mm),
                 ("20/40, starting cash 40k", "big", 500, 40000, mm), ("self-play (8 copies)", "self", 500, 100000, mm),
                 ("cheap field", "cheap", 500, 100000, mm)]
    res = {"base": sc.BASE, "arms": ARMS, "results": {}}
    with ProcessPoolExecutor(max_workers=12) as pool:
        for k0, (name, field, T, cash, games) in enumerate(scenarios):
            t0 = time.time()
            seed0 = 14_000_000 + k0 * 100_000
            rows = list(pool.map(play, [(g, field, T, cash, specs) for g in range(seed0, seed0 + games)], chunksize=4))
            res["results"][name] = {a: sc.summary(rows, k) for k, (a, _) in enumerate(arms, start=1)}
            print(f"== {name} ({games} games, {time.time() - t0:.0f}s)", flush=True)
            for a, s in res["results"][name].items():
                print(f"   {a:42} x{s['x']:.3f} [{s['ci95'][0]:.3f}, {s['ci95'][1]:.3f}] better {s['better']:.0%} "
                      f"p10 {s['p10']:.3f} 0-store {s['zero_store']} (ref {s['ref_zero_store']})", flush=True)
    (HERE / "confirm.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
