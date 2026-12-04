"""Strict self-improvement loop on the final-like field (team/ORGANIZER_FACTS.md).

Field per game: 20 teams, 39-store generated map (13 players x 3), max 2 stores/team, SEQUENTIAL,
hidden demand/elasticity/penalty/rating sampled from the X4 prior (game length fixed per run),
15 of our seats rotating over the variants + 5 zoo seats (rotating types).
Metric: score / median champion score in the same game (pooled over seats), plus a paired
per-game ratio vs a reference variant and the share of our seats that end with 0 stores (DNQ).

    uv run --project bots python bots/learn/loop_final.py   # runs the hypothesis queue (see main)
"""

from __future__ import annotations

import json
import os
import statistics as st
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim import engine as E  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
ZOO = ["zoo_aggressive", "zoo_passive", "zoo_undercut", "zoo_premium", "zoo_go", "zoo_random"]
A_PARAMS = json.loads((ROOT / "docs/results/M7/m7a_confirm.json").read_text())["params"]
CHAMP = {"name": "baseline"}


def a_with(**kw) -> dict:
    return {"name": "auction_a1", "params": {**A_PARAMS, **kw}}


def _game(args):
    g, off, ticks, names, pols, n_teams, n_zoo, players = args
    s = E.eval_kernel({"op": "sample_settings", "seed": off + 7000 + g})
    settings = {"playing_ticks": ticks, "n_teams": n_teams, "max_stores_per_team": 2, "auction": "SEQUENTIAL",
                "demand_per_customer": s["demand_per_customer"], "elasticity_k": s["elasticity_k"],
                "cancel_penalty_pct": s["cancel_penalty_pct"], "initial_rating": s["initial_rating"]}
    n_ours = n_teams - n_zoo
    seats = [names[(i + g) % len(names)] for i in range(n_ours)]
    policies = [pols[k] for k in seats] + [{"name": ZOO[(g + j) % len(ZOO)]} for j in range(n_zoo)]
    r = E.run_one({"map": {"generate": off + 9000 + g, "players": players}, "settings": settings,
                   "policies": policies, "seed": off + g})
    return seats, r["scores"][:n_ours], r["stores_won"][:n_ours]


def field(variants: dict, games: int, ticks: int, off: int, n_teams: int = 20, n_zoo: int = 5,
          players: int = 13, ref: str | None = None) -> dict:
    pols = {"champion": CHAMP, **variants}
    names = list(pols)
    jobs = [(g, off, ticks, names, pols, n_teams, n_zoo, players) for g in range(games)]
    with ProcessPoolExecutor(max_workers=min(18, os.cpu_count() or 4)) as ex:
        out = list(ex.map(_game, jobs, chunksize=4))
    ratio = {k: [] for k in names}
    zero = {k: [0, 0] for k in names}
    paired = {k: [] for k in names}
    for seats, scores, won in out:
        champ = [s for k, s in zip(seats, scores) if k == "champion"]
        base = st.median(champ) if champ else 1
        per = {}
        for k, s, w in zip(seats, scores, won):
            ratio[k].append(s / base)
            zero[k][0] += w == 0
            zero[k][1] += 1
            per.setdefault(k, []).append(s)
        if ref and ref in per:
            for k, v in per.items():
                paired[k].append(st.mean(v) / st.mean(per[ref]))
    res = {}
    for k in names:
        v = sorted(ratio[k])
        res[k] = {"median": round(st.median(v), 4), "mean": round(st.mean(v), 4), "p10": round(v[len(v) // 10], 4),
                  "zero_store": round(zero[k][0] / max(1, zero[k][1]), 4), "n": len(v)}
        if paired[k]:
            res[k]["paired_vs_ref"] = round(st.median(paired[k]), 4)
    return res


def fmt(res: dict) -> str:
    return "\n".join(f"  {k:>18}: " + " ".join(f"{m} {v}" for m, v in r.items()) for k, r in res.items())


if __name__ == "__main__":
    # {"variants": {"name": {"a": {...A overrides}} | full policy spec}, "games", "ticks", "off", "ref", ...}
    spec = json.loads(Path(sys.argv[1]).read_text() if sys.argv[1].endswith(".json") else sys.argv[1])
    base = spec.get("base", {})  # overrides applied to every {"a": ...} variant (the current best)
    var = {k: (a_with(**{**base, **v["a"]}) if "a" in v else v) for k, v in spec["variants"].items()}
    print(fmt(field(var, spec.get("games", 200), spec.get("ticks", 500),
                    spec.get("off", 0), spec.get("n_teams", 20), spec.get("n_zoo", 5), spec.get("players", 13),
                    spec.get("ref"))))
