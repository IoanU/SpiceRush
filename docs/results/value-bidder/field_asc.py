"""Paired test in a game-4-like field, ASCENDING auction model (run from bots/).

The sim's cap auction (winner pays the runner-up's cap + 1) models a well-played ascending live round
(docs/results/bidding/BENCHMARK.md section 5), so every seat bids its policy's cap, no sniper wrappers.
Seats: 3 Champions, 3 C++ baselines, 3 Python baselines (= baseline policy), 3 zoo aggressive, and the bid models
M1, M2, M3, M4 (x2, M4 x1 + M4 snipe x1 -> 8). Two Champion seats are the subject: played once as the champion,
once as the candidate (same map, settings, seed). Maps generate_map(g, 20, 2); sampled settings, T = 500.
    python field_asc.py experiments.json [games] [start]
experiments: [{"name", "over": {...candidate params on top of the champion...}, "copies": n rival copies}]
"""
import json, random, statistics, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from learn import compare  # noqa: E402
from sim import engine  # noqa: E402

REPO = Path.cwd().parent
CHAMP = json.loads((REPO / "workflow" / "champion.json").read_text(encoding="utf-8"))
CAND = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (REPO / "workflow" / "candidates").glob("*.json")}
LINEUP = ["champion"] * 3 + ["baseline"] * 6 + ["zoo_aggressive"] * 3 + \
         ["bid_uniform", "bid_uniform", "bid_global", "bid_global", "bid_top2", "bid_top2", "bid_live3", "bid_live3_snipe"]


def seat(label, extra=None):
    if label == "champion":
        return {"name": CHAMP["strategy"], "params": {**CHAMP["params"], **(extra or {})}}
    if label in ("baseline", "zoo_aggressive"):
        return {"name": label, "params": {"playing_ticks": 500}}
    return {"name": CHAMP["strategy"], "params": {**CHAMP["params"], **CAND[label]["params"]}}


def play(g, over, copies=0):
    m = engine.eval_kernel({"op": "generate_map", "seed": g, "players": 20, "stores_per_player": 2})
    st = compare._settings(g)
    st.update({"playing_ticks": 500, "n_teams": 20, "auction": "SEQUENTIAL"})
    labels = LINEUP[:]
    random.Random(g).shuffle(labels)
    champs = [i for i, l in enumerate(labels) if l == "champion"]
    subject = champs[:2]
    copy_seats = (champs[2:] + [i for i, l in enumerate(labels) if l.startswith("bid_")])[:copies]
    out = {"g": g}
    for tag, extra in (("base", {}), ("cand", over)):
        pols = [seat("champion", extra) if i in subject else seat("champion", over) if i in copy_seats else seat(l)
                for i, l in enumerate(labels)]
        r = engine.run_one({"map": m, "settings": st, "policies": pols, "seed": g})
        out[tag] = sum(r["scores"][i] for i in subject) / 2
        out[tag + "_zero"] = sum(r["stores_won"][i] == 0 for i in subject)
        out[tag + "_one"] = sum(r["stores_won"][i] == 1 for i in subject)
        ranks = sorted(range(20), key=lambda i: -r["scores"][i])
        out[tag + "_rank"] = statistics.mean(ranks.index(i) + 1 for i in subject)
        out[tag + "_paid"] = sum(a["price"] or 0 for a in r["auction"] if a["winner"] in subject) / 2
    return out


def main():
    exps = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    games = int(sys.argv[2]) if len(sys.argv) > 2 else 100
    start = int(sys.argv[3]) if len(sys.argv) > 3 else 1_000_000
    for e in exps:
        t0 = time.time()
        with ProcessPoolExecutor(max_workers=10) as ex:
            rows = list(ex.map(play, range(start, start + games), [e["over"]] * games,
                               [e.get("copies", 0)] * games, chunksize=4))
        rat = sorted(r["cand"] / r["base"] for r in rows if r["base"] > 0)
        rng = random.Random(1)
        meds = sorted(statistics.median(rng.choices(rat, k=len(rat))) for _ in range(1000))
        def tot(k):
            return sum(r[k] for r in rows)
        print(f"== {e['name']}  ({time.time() - t0:.0f}s, {len(rat)} games)")
        print(f"   median {statistics.median(rat):.3f} [{meds[25]:.3f}, {meds[975]:.3f}]  mean {statistics.mean(rat):.3f}  "
              f"p10 {rat[len(rat) // 10]:.3f}  better {sum(x > 1 for x in rat) / len(rat):.0%}  "
              f"rank {statistics.mean(r['base_rank'] for r in rows):.1f} -> {statistics.mean(r['cand_rank'] for r in rows):.1f}  "
              f"0-store {tot('base_zero')} -> {tot('cand_zero')}  1-store {tot('base_one')} -> {tot('cand_one')}  "
              f"paid/seat {tot('base_paid') / len(rows):,.0f} -> {tot('cand_paid') / len(rows):,.0f}")


if __name__ == "__main__":
    main()
