"""X3 batch runner: throughput by thread count + the first final-like dataset.

    uv run --group ml python -m viz.figures_x3 bench          # docs/results/X3/throughput.png + charts.json
    uv run --group ml python -m viz.figures_x3 dataset        # data/x3/final-5k (5,000 final-like games)
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from sim import engine as E  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "docs" / "results" / "X3"
A = json.loads((REPO / "docs/results/M7/m7a_confirm.json").read_text(encoding="utf-8"))["params"]
C = json.loads((REPO / "docs/results/M7/robust_regimes.json").read_text(encoding="utf-8"))["safe_params"]
ZOO = ["zoo_aggressive", "zoo_passive", "zoo_undercut", "zoo_premium", "zoo_go", "zoo_random"]


def final_like(games: int, threads: int, seed0: int = 1) -> dict:
    """Organizers' final (team/ORGANIZER_FACTS.md): ~500 ticks, 20 teams, ~40 outposts (13-14 player
    maps = 39-42 stores), max 2 per team, SEQUENTIAL; hidden demand/k/penalty/rating sampled."""
    return {"games": games, "seed0": seed0, "shard_size": 1000, "threads": threads,
            "map": {"generate_players": [13, 14]}, "sample_settings": True,
            "settings": {"playing_ticks": 500, "max_stores_per_team": 2, "auction": "SEQUENTIAL"},
            "policies": [{"label": "champion", "name": "baseline"},
                         {"label": "A", "name": "auction_a1", "params": A},
                         {"label": "C", "name": "baseline", "params": C}],
            "seats": 15, "rotate": True, "zoo": ZOO, "zoo_seats": 5}


def short_default(games: int, threads: int) -> dict:
    return {"games": games, "seed0": 1, "shard_size": 100000, "threads": threads, "map": "default",
            "settings": {"playing_ticks": 50}, "policies": ["baseline"], "seats": 8, "rotate": False}


def rate(cfg: dict) -> float:
    d = Path(tempfile.mkdtemp(prefix="x3bench_"))
    try:
        t0 = time.perf_counter()
        E.run_batch(cfg, d)
        return cfg["games"] / (time.perf_counter() - t0)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def bench() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    cores = os.cpu_count() or 1
    ths = sorted({1, 2, 4, 8, 12, 16, cores} & set(range(1, cores + 1)))
    long_r = {t: rate(final_like(max(10, 6 * t), t)) for t in ths}
    short_r = {t: rate(short_default(max(400, 300 * t), t)) for t in ths}
    fig, ax = plt.subplots(1, 2, figsize=(12, 4))
    for a, r, title in ((ax[0], long_r, "Final-like game: 500 ticks, 20 teams, ~40 outposts"),
                        (ax[1], short_r, "Short game: Default map, 50 ticks, 8 teams")):
        a.plot(list(r), list(r.values()), "o-", color="#7c3aed", lw=2)
        for t, v in r.items():
            a.annotate(f"{v:,.0f}", (t, v), textcoords="offset points", xytext=(0, 7), ha="center", fontsize=8)
        a.set_xlabel("CPU threads")
        a.set_ylabel("games per second")
        a.set_title(title, fontsize=10)
        a.grid(alpha=0.3)
    fig.suptitle(f"Batch runner (X3): practice games per second vs CPU threads ({cores}-thread laptop)")
    fig.tight_layout()
    fig.savefig(OUT / "throughput.png", dpi=130)
    plt.close(fig)
    lo, hi = long_r[1], long_r[max(long_r)]
    so, sh = short_r[1], short_r[max(short_r)]
    charts = {
        "explain": [
            {"t": "Every core plays its own games",
             "d": f"The batch runner hands game numbers to {cores} worker threads; each plays whole games "
                  "in the C++ engine and the results are written in game order, so the files are identical "
                  "whatever the thread count."},
            {"t": "Fair comparisons (common random numbers)",
             "d": "Game g always gets the same map, hidden settings and seed; the strategies we compare "
                  "rotate through the seats, so differences come from the strategy, not from luck."},
            {"t": "Resumable shards",
             "d": "Results go to files of 1,000 games plus a manifest; an interrupted run continues where "
                  "it stopped, and a different config in the same folder is refused."},
        ],
        "kpis": [{"label": "final-like games/s, all cores", "value": round(hi, 1)},
                 {"label": "speed-up vs 1 thread", "value": round(hi / lo, 1), "unit": "x"},
                 {"label": "short games/s, all cores", "value": round(sh)},
                 {"label": "hours for 100k final-like games", "value": round(100_000 / hi / 3600, 1)}],
        "charts": [
            {"type": "bars", "title": "Final-like games per second (500 ticks, 20 teams, ~40 outposts)",
             "labels": [f"{t} thread{'s' if t > 1 else ''}" for t in long_r], "values": [round(v, 1) for v in long_r.values()],
             "unit": " games/s", "highlight": f"{max(long_r)} threads",
             "caption": "Seats: champion / combo A / combo C rotating over 15 seats + 5 zoo opponents; hidden settings sampled per game."},
            {"type": "bars", "title": "Short games per second (Default map, 50 ticks, 8 baseline teams)",
             "labels": [f"{t} thread{'s' if t > 1 else ''}" for t in short_r], "values": [round(v) for v in short_r.values()],
             "unit": " games/s", "highlight": f"{max(short_r)} threads"},
        ],
    }
    (OUT / "charts.json").write_text(json.dumps(charts, indent=1), encoding="utf-8")
    print(json.dumps({"final_like": long_r, "short": short_r}))


def dataset(games: int = 5000) -> None:
    out = REPO / "data" / "x3" / "final-5k"
    t0 = time.perf_counter()
    E.run_batch(final_like(games, 0), out)
    dt = time.perf_counter() - t0
    from sim.load import load_rows

    rows = load_rows(out)
    print(json.dumps({"dir": str(out.relative_to(REPO)), "rows": len(rows), "games": games,
                      "seconds": round(dt, 1), "games_per_s": round(games / dt, 2)}))


if __name__ == "__main__":
    {"bench": bench, "dataset": dataset}[sys.argv[1]]()
