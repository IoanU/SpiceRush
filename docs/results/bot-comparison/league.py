"""League of every bot we have (run from bots/). Ascending auction model = the sim's cap auction.

Each game: 20 seats drawn uniformly at random from the bot pool (so every bot meets the average field),
a generated 40-store map (generate_map(g, 20, 2)), sampled hidden settings with T = 500. Per bot: score,
rank, win / top-3 / bottom-3 rates, stores won (0 / 1 / 2), price paid, the customer potential of the stores
won, and score per potential (how well it plays the stores it got).
In the sim the C++ and the Python baseline are the same policy ("baseline"); bid_live3 and bid_live3_snipe
differ only in live sniping (snipe_attempts), so the sim plays them identically: each is listed once.
    python league.py GAMES [START] > out
"""
import json, random, statistics, sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from learn import compare  # noqa: E402
from sim import engine  # noqa: E402

REPO = Path.cwd().parent
CHAMP = json.loads((REPO / "workflow" / "champion.json").read_text(encoding="utf-8"))
CAND = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (REPO / "workflow" / "candidates").glob("*.json")}
POOL = ["champion", "value_bidder", "bid_uniform", "bid_global", "bid_top2", "bid_live3",
        "baseline", "zoo_aggressive", "zoo_passive", "zoo_undercut", "zoo_premium", "zoo_go", "zoo_random"]


def spec(b):
    if b == "champion":
        return {"name": CHAMP["strategy"], "params": CHAMP["params"]}
    if b in CAND:
        return {"name": CHAMP["strategy"], "params": {**CHAMP["params"], **CAND[b]["params"]}}
    return {"name": b, "params": {"playing_ticks": 500}} if b != "zoo_go" else {"name": b}


def play(g):
    rng = random.Random(g)
    lineup = [rng.choice(POOL) for _ in range(20)]
    m = engine.eval_kernel({"op": "generate_map", "seed": g, "players": 20, "stores_per_player": 2})
    st = compare._settings(g)
    st.update({"playing_ticks": 500, "n_teams": 20, "auction": "SEQUENTIAL"})
    r = engine.run_one({"map": m, "settings": st, "policies": [spec(b) for b in lineup], "seed": g})
    pop = {z["id"]: z["population"] for z in m["zones"]}
    members = defaultdict(int)
    for s in m["stores"]:
        for zz in s["zones"]:
            members[zz] += 1
    pot = {s["id"]: sum(pop[zz] / members[zz] for zz in s["zones"]) for s in m["stores"]}
    paid, potw = defaultdict(int), defaultdict(float)
    for a in r["auction"]:
        if a["winner"] is not None and a["winner"] >= 0:
            paid[a["winner"]] += a["price"] or 0
            potw[a["winner"]] += pot[a["store_id"]]
    order = sorted(range(20), key=lambda i: -r["scores"][i])
    rank = {i: order.index(i) + 1 for i in range(20)}
    return [{"bot": lineup[i], "score": r["scores"][i], "rank": rank[i], "won": r["stores_won"][i],
             "paid": paid[i], "pot": potw[i]} for i in range(20)]


def main():
    games = int(sys.argv[1])
    start = int(sys.argv[2]) if len(sys.argv) > 2 else 3_000_000
    with ProcessPoolExecutor(max_workers=10) as ex:
        rows = [x for game in ex.map(play, range(start, start + games), chunksize=8) for x in game]
    by = defaultdict(list)
    for x in rows:
        by[x["bot"]].append(x)
    res = []
    for b, xs in by.items():
        n = len(xs)
        sc = [x["score"] for x in xs]
        res.append({"bot": b, "seats": n, "mean_score": statistics.mean(sc), "median_score": statistics.median(sc),
                    "sd_score": statistics.pstdev(sc), "mean_rank": statistics.mean(x["rank"] for x in xs),
                    "win": sum(x["rank"] == 1 for x in xs) / n, "top3": sum(x["rank"] <= 3 for x in xs) / n,
                    "bottom3": sum(x["rank"] >= 18 for x in xs) / n,
                    "zero": sum(x["won"] == 0 for x in xs) / n, "one": sum(x["won"] == 1 for x in xs) / n,
                    "paid": statistics.mean(x["paid"] for x in xs), "pot": statistics.mean(x["pot"] for x in xs),
                    "per_pot": statistics.mean([x["score"] / x["pot"] for x in xs if x["pot"] > 0] or [0]),
                    "p10_score": sorted(sc)[n // 10]})
    res.sort(key=lambda r: -r["mean_score"])
    print(json.dumps(res))


if __name__ == "__main__":
    main()
