"""Disqualification (zero-store) risk vs high-paying rivals (X's arms-race fields, docs/results/vb09-vs-champion),
on the competition settings (20/40, 500 ticks, 100k). Subjects: 4 seats; rivals: 16 seats.
  clone16      : the 16 rivals are the subject's base bot itself (VB-09 by default)
  high payers  : 6 VB-09, 4 VB-07, 2 VB, 2 champion matei, 2 colleagues
Auction models: "cap" (ascending, the runner-up's cap + 1) and "sniper" (one last-second shot per team, compare.py).
Specs are paired on the same games (first spec = reference for the ratios). Reports x ref, better, p10 and the
zero-store / one-store seat counts of every spec.
Run from bots/:  python ../docs/results/context-strategies/dnq.py GAMES spec1,spec2,...  (catalog ids or id+json)
"""
import importlib.util, json, math, random, statistics, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
HERE = Path(__file__).parent
_s = importlib.util.spec_from_file_location("ga", str(HERE.parent / "ga" / "ga.py"))
ga = importlib.util.module_from_spec(_s)
_s.loader.exec_module(ga)
from learn import compare  # noqa: E402
from sim import engine  # noqa: E402

FIELDS = {
    "clone16 (16 rivals = VB-09)": ["value_bidder_afford"] * 16,
    "high payers": ["value_bidder_afford"] * 6 + ["value_bidder_plus_plus"] * 4 + ["value_bidder"] * 2 +
                   ["champion_matei"] * 2 + ["champion_colleagues"] * 2,
}


def parse(spec):
    """'id' or 'id{"param": v}' -> policy spec"""
    if "{" in spec:
        i = spec.index("{")
        base = ga.rival(spec[:i])
        return {**base, "params": {**base["params"], **json.loads(spec[i:])}}
    return ga.rival(spec)


def play(args):
    g, field, regime, specs = args
    m = engine.eval_kernel({"op": "generate_map", "seed": g, "players": 20, "stores_per_player": 2})
    st = compare._settings(g)
    st.update({"playing_ticks": 500, "starting_cash": 100000, "n_teams": 20, "auction": "SEQUENTIAL",
               "max_stores_per_team": 2})
    labels = FIELDS[field] + ["SUBJECT"] * 4
    random.Random(g).shuffle(labels)
    subj = [i for i, l in enumerate(labels) if l == "SUBJECT"]
    riv = {l: compare.regime_spec(ga.rival(l, 500), regime) for l in set(labels) if l != "SUBJECT"}
    out = []
    for s in specs:
        pols = [compare.regime_spec(s, regime) if l == "SUBJECT" else riv[l] for l in labels]
        r = engine.run_one({"map": m, "settings": st, "policies": pols, "seed": g})
        out.append((statistics.mean(r["scores"][i] for i in subj), sum(r["stores_won"][i] == 0 for i in subj),
                    sum(r["stores_won"][i] == 1 for i in subj)))
    return out


def main():
    ga.low_priority()
    games = int(sys.argv[1])
    names = sys.argv[2].split(",")
    specs = [parse(n) for n in names]
    res = {"specs": names, "results": {}}
    with ProcessPoolExecutor(max_workers=12) as pool:
        for k, (field, regime) in enumerate([(f, r) for r in ("cap", "sniper") for f in FIELDS]):
            t0 = time.time()
            seed0 = 23_000_000 + k * 100_000
            rows = list(pool.map(play, [(g, field, regime, specs) for g in range(seed0, seed0 + games)], chunksize=4))
            name = f"{field} / {regime}"
            res["results"][name] = {}
            print(f"== {name} ({games} games, {time.time() - t0:.0f}s), seats per spec {4 * games}", flush=True)
            for j, n in enumerate(names):
                lr = [math.log(max(r[j][0], 1) / max(r[0][0], 1)) for r in rows]
                ratios = sorted(math.exp(x) for x in lr)
                s = {"x_ref": round(math.exp(statistics.mean(lr)), 4), "better": round(sum(x > 0 for x in lr) / len(lr), 3),
                     "p10": round(ratios[len(ratios) // 10], 4), "zero_store": sum(r[j][1] for r in rows),
                     "one_store": sum(r[j][2] for r in rows)}
                res["results"][name][n] = s
                print(f"   {n[:60]:60} x{s['x_ref']:.3f} better {s['better']:.0%} p10 {s['p10']:.3f} "
                      f"0-store {s['zero_store']:5d}  1-store {s['one_store']:5d}", flush=True)
    tag = str(abs(hash(sys.argv[2])) % 100000)
    (HERE / f"dnq_{tag}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
