"""Store-valuation dataset: many sim games over varied maps, hidden settings and lineups (run from bots/).

Per game g: players P (20 with p 0.6, else 12..19), stores per player (2 with p 0.8, else 3), the map from
generate_map_gen (map + its hidden generator parameters), the hidden game settings from sample_settings
(n_teams = P, 2 stores per team, SEQUENTIAL), and a random lineup in which at least half the seats play
PLAYING like us (champion params: champion, value bidder, bid models). The cap auction = ascending model.
One JSON line per game: seed, P, spp, settings, gen, lineup, auction (store, winner, price, order),
store_profit, scores. The map is not stored: generate_map_gen(seed, P, spp) rebuilds it.
    python gen_data.py OUT.jsonl GAMES [START]
"""
import json, random, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from sim import engine  # noqa: E402

REPO = Path.cwd().parent
CHAMP = json.loads((REPO / "workflow" / "champion.json").read_text(encoding="utf-8"))
CAND = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (REPO / "workflow" / "candidates").glob("*.json")}
OURS = ["champion", "value_bidder", "bid_uniform", "bid_global", "bid_top2", "bid_live3"]
OTHERS = ["baseline", "zoo_aggressive", "zoo_passive", "zoo_undercut", "zoo_premium", "zoo_random"]


def spec(label, T):
    if label == "champion":
        return {"name": CHAMP["strategy"], "params": {**CHAMP["params"], "playing_ticks": T}}
    if label in CAND:
        return {"name": CHAMP["strategy"], "params": {**CHAMP["params"], **CAND[label]["params"], "playing_ticks": T}}
    return {"name": label, "params": {"playing_ticks": T}}


def one(g):
    rng = random.Random(g * 7919 + 17)
    P = 20 if rng.random() < 0.6 else rng.randint(12, 19)
    spp = 2 if rng.random() < 0.8 else 3
    mg = engine.eval_kernel({"op": "generate_map_gen", "seed": g, "players": P, "stores_per_player": spp})
    s = engine.eval_kernel({"op": "sample_settings", "seed": g})
    st = {k: s[k] for k in ("playing_ticks", "demand_per_customer", "elasticity_k", "cancel_penalty_pct", "initial_rating")}
    st.update({"n_teams": P, "max_stores_per_team": 2, "auction": "SEQUENTIAL"})
    n_ours = rng.randint((P + 1) // 2, P)
    lineup = [rng.choice(OURS) for _ in range(n_ours)] + [rng.choice(OTHERS) for _ in range(P - n_ours)]
    rng.shuffle(lineup)
    T = st["playing_ticks"]
    r = engine.run_one({"map": mg["map"], "settings": st, "policies": [spec(l, T) for l in lineup], "seed": g})
    return {"seed": g, "P": P, "spp": spp, "settings": st, "gen": mg["gen"], "lineup": lineup,
            "auction": r["auction"], "store_ids": r["store_ids"], "store_profit": r["store_profit"],
            "scores": r["scores"], "stores_won": r["stores_won"]}


def main():
    out, games = Path(sys.argv[1]), int(sys.argv[2])
    start = int(sys.argv[3]) if len(sys.argv) > 3 else 2_000_000
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=10) as ex, open(out, "w", encoding="utf-8") as f:
        for i, row in enumerate(ex.map(one, range(start, start + games), chunksize=8), 1):
            f.write(json.dumps(row, separators=(",", ":")) + "\n")
            if i % 2000 == 0:
                print(f"{i} games, {time.time() - t0:.0f}s", flush=True)
    print(f"done: {games} games in {time.time() - t0:.0f}s -> {out}")


if __name__ == "__main__":
    main()
