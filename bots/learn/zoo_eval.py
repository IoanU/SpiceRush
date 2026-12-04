"""Mixed-field tournament of the C++ policies (M2 rival zoo) on generated maps + sampled settings.

Every game: a Las Vegas map for 8 players (X4 generator) or the Default map, hidden settings from
the Monte Carlo prior (sample_settings), and one lineup with seats shuffled by the game seed.
Common random numbers: game g uses the same map/settings/seed for every lineup compared.

    uv run python -m learn.zoo_eval --games 400 --out ../docs/results/M2
"""

from __future__ import annotations

import argparse
import json
import os
import random
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from sim import engine

LINEUP = ["baseline", "baseline", "zoo_aggressive", "zoo_passive", "zoo_undercut", "zoo_premium",
          "zoo_go", "zoo_random"]


def game_config(g: int, lineup: list[str], default_map_every: int = 4) -> tuple[dict, list[str]]:
    rng = random.Random(1_000_003 * g + 17)
    seats = lineup[:]
    rng.shuffle(seats)
    st = engine.eval_kernel({"op": "sample_settings", "seed": g})
    settings = {k: st[k] for k in ("playing_ticks", "max_stores_per_team", "demand_per_customer", "elasticity_k",
                                   "cancel_penalty_pct", "initial_rating")}
    settings["auction"] = "ZONE_PARALLEL" if st["zone_parallel"] else "SEQUENTIAL"
    m = "default" if g % default_map_every == 0 else engine.eval_kernel(
        {"op": "generate_map", "seed": g, "players": len(seats), "stores_per_player": 2})
    return {"map": m, "settings": settings, "policies": seats, "seed": g}, seats


def play(g: int, lineup: list[str]) -> list[dict]:
    cfg, seats = game_config(g, lineup)
    r = engine.run_one(cfg)
    ranks = sorted(range(len(seats)), key=lambda i: -r["scores"][i])
    rank_of = {i: k + 1 for k, i in enumerate(ranks)}
    return [{"game": g, "seat": i, "policy": seats[i], "score": r["scores"][i], "stores": r["stores_won"][i],
             "rank": rank_of[i], "ticks": cfg["settings"]["playing_ticks"], "auction": cfg["settings"]["auction"],
             "map": "default" if cfg["map"] == "default" else "generated"} for i in range(len(seats))]


def run(games: int, lineup: list[str], workers: int) -> list[dict]:
    rows: list[dict] = []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for out in ex.map(play, range(games), [lineup] * games, chunksize=8):
            rows.extend(out)
    return rows


def summarize(rows: list[dict]) -> dict:
    out = {}
    for p in dict.fromkeys(r["policy"] for r in rows):
        rs = sorted(r["score"] for r in rows if r["policy"] == p)
        n = len(rs)
        out[p] = {"n": n, "mean": sum(rs) / n, "median": rs[n // 2], "p10": rs[n // 10],
                  "mean_rank": sum(r["rank"] for r in rows if r["policy"] == p) / n,
                  "zero_store_rate": sum(r["stores"] == 0 for r in rows if r["policy"] == p) / n,
                  "win_rate": sum(r["rank"] == 1 for r in rows if r["policy"] == p) / n}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=400)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()
    rows = run(a.games, LINEUP, a.workers)
    s = summarize(rows)
    for p, v in sorted(s.items(), key=lambda kv: kv[1]["mean_rank"]):
        print(f"{p:16s} mean {v['mean']:>10.0f}  median {v['median']:>8d}  p10 {v['p10']:>8d}  "
              f"rank {v['mean_rank']:.2f}  win {v['win_rate']:.2f}  zero-store {v['zero_store_rate']:.3f}")
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "zoo_summary.json").write_text(json.dumps({"games": a.games, "lineup": LINEUP, "summary": s}, indent=1))
        with open(a.out / "zoo_games.csv", "w") as f:
            f.write(",".join(rows[0]) + "\n")
            for r in rows:
                f.write(",".join(str(r[k]) for k in rows[0]) + "\n")


if __name__ == "__main__":
    main()
