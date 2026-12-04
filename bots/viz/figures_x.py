"""Figures for X's finished tasks (docs/results/<task>/), shown in the dashboard info boxes.

    uv run python -m viz.figures_x            # from bots/, after building the engine
"""

from __future__ import annotations

import math
import statistics
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from sim import engine as E  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "docs" / "results"
INK, MUTED, ACCENT, ZONE, STORE = "#1f2937", "#6b7280", "#7c3aed", "#c4b5fd", "#0891b2"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#d1d5db", "axes.labelcolor": INK,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False,
                     "axes.spines.right": False})


def draw_map(ax, m: dict, title: str) -> None:
    zones = m["zones"]
    n = len(zones)
    pos = {z["id"]: (math.cos(2 * math.pi * i / n), math.sin(2 * math.pi * i / n)) for i, z in enumerate(zones)}
    pop = {z["id"]: z["population"] for z in zones}
    for k, s in enumerate(m["stores"]):
        xs = [pos[z][0] for z in s["zones"]]
        ys = [pos[z][1] for z in s["zones"]]
        cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
        ang = 2.4 * k
        r = 0.22 if len(s["zones"]) == 1 else 0.0
        sx, sy = cx * (0.62 if len(s["zones"]) == 1 else 1) + r * math.cos(ang) * 0.5, cy * (0.62 if len(s["zones"]) == 1 else 1) + r * math.sin(ang) * 0.5
        for z in s["zones"]:
            ax.plot([sx, pos[z][0]], [sy, pos[z][1]], color="#e5e7eb", lw=0.8, zorder=1)
        ax.scatter([sx], [sy], s=s["shelf_capacity"] / 6, color=STORE if len(s["zones"]) == 1 else ACCENT,
                   edgecolor="white", lw=0.6, zorder=3)
    for z in zones:
        x, y = pos[z["id"]]
        ax.scatter([x], [y], s=pop[z["id"]] * 1.4, color=ZONE, alpha=0.55, edgecolor=ACCENT, lw=0.8, zorder=2)
        ax.text(x, y, str(pop[z["id"]]), ha="center", va="center", fontsize=7, color=INK, zorder=4)
    caps = sum(s["capacity"] for s in m["suppliers"])
    prices = [s["price"] for s in m["suppliers"]]
    ax.set_title(f"{title}\n{n} zones · {len(m['stores'])} stores · supply {caps}/tick · prices {min(prices)}–{max(prices)}",
                 fontsize=9, color=INK)
    ax.set_aspect("equal")
    ax.axis("off")


def fig_x4() -> list[tuple[str, str]]:
    d = OUT / "X4"
    d.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 4, figsize=(16, 4.4))
    draw_map(axes[0], E.eval_kernel({"op": "default_map"}), "Default map (organizers)")
    for ax, seed in zip(axes[1:], (11, 22, 33)):
        draw_map(ax, E.eval_kernel({"op": "generate_map", "seed": seed, "players": 8}), f"Generated, seed {seed}")
    fig.text(0.5, 0.01, "Lilac circles = zones (size = population) · blue dots = one-zone stores, purple = two-zone stores (size = shelf)",
             ha="center", color=MUTED, fontsize=9)
    fig.tight_layout(rect=(0, 0.04, 1, 0.93))
    fig.savefig(d / "maps.png", dpi=130)
    plt.close(fig)

    dm = E.eval_kernel({"op": "default_map"})
    stats = {"pop": [], "zones": [], "cap": [], "per_zone": []}
    for seed in range(1, 2001):
        m = E.eval_kernel({"op": "generate_map", "seed": seed, "players": 8})
        stats["pop"].append(sum(z["population"] for z in m["zones"]))
        stats["zones"].append(len(m["zones"]))
        stats["cap"].append(sum(s["capacity"] for s in m["suppliers"]))
        stats["per_zone"].append(sum(len(s["zones"]) for s in m["stores"]) / len(m["zones"]))
    ref = {"pop": sum(z["population"] for z in dm["zones"]), "zones": len(dm["zones"]),
           "cap": sum(s["capacity"] for s in dm["suppliers"]),
           "per_zone": sum(len(s["zones"]) for s in dm["stores"]) / len(dm["zones"])}
    labels = {"pop": "Total population", "zones": "Number of zones", "cap": "Supplier capacity / tick",
              "per_zone": "Stores per zone"}
    fig, axes = plt.subplots(1, 4, figsize=(16, 3.4))
    for ax, k in zip(axes, labels):
        ax.hist(stats[k], bins=30, color=ZONE, edgecolor=ACCENT, lw=0.4)
        ax.axvline(ref[k], color=INK, lw=1.6)
        ax.text(ref[k], ax.get_ylim()[1] * 0.92, " Default map", color=INK, fontsize=8)
        ax.set_title(labels[k], fontsize=10, color=INK)
    fig.suptitle("2 000 generated 8-player maps vs the organizers' Default map", color=INK)
    fig.tight_layout()
    fig.savefig(d / "distributions.png", dpi=130)
    plt.close(fig)
    return [("X4", "docs/results/X4/maps.png Default map vs three generated maps (same generator rules as the organizers)"),
            ("X4", "docs/results/X4/distributions.png 2 000 generated maps: population, zones, supply and stores-per-zone vs Default")]


def fig_x1() -> list[tuple[str, str]]:
    d = OUT / "X1"
    d.mkdir(parents=True, exist_ok=True)
    rows = []
    for label, mp in (("Default map", "default"), ("Generated 8p", {"generate": 5, "players": 8}),
                      ("Generated 16p", {"generate": 5, "players": 16})):
        n_teams = 16 if "16p" in label else 8
        cfg = {"map": mp, "policies": ["fixed"] * n_teams, "settings": {"playing_ticks": 50}}
        E.run_one({**cfg, "seed": 0})
        t0, n = time.perf_counter(), 300
        for s in range(n):
            E.run_one({**cfg, "seed": s})
        rows.append((label, n / (time.perf_counter() - t0)))
    scores = []
    for s in range(400):
        r = E.run_one({"map": {"generate": s + 1, "players": 8}, "policies": ["fixed"] * 8, "seed": s,
                       "settings": {"playing_ticks": 50}})
        scores += r["scores"]
    fig, (a, b) = plt.subplots(1, 2, figsize=(12, 3.8), gridspec_kw={"width_ratios": [1, 1.3]})
    a.barh([r[0] for r in rows], [r[1] for r in rows], color=ACCENT)
    for i, (_, v) in enumerate(rows):
        a.text(v, i, f"  {v:,.0f}", va="center", color=INK, fontsize=9)
    a.set_xlabel("games per second, 1 thread (via Python, incl. JSON)")
    a.set_title("C++ engine speed — 50-tick games", color=INK)
    b.hist(scores, bins=40, color=ZONE, edgecolor=ACCENT, lw=0.4)
    b.axvline(100_000, color=INK, lw=1.2)
    b.text(100_000, b.get_ylim()[1] * 0.9, " starting cash", fontsize=8, color=INK)
    b.set_title(f"Final scores of the placeholder policy, 400 generated maps (median {statistics.median(scores):,.0f})",
                fontsize=9.5, color=INK)
    b.set_xlabel("net worth at the end")
    fig.tight_layout()
    fig.savefig(d / "engine.png", dpi=130)
    plt.close(fig)
    best = max(r[1] for r in rows)
    return [("X1", f"docs/results/X1/engine.png Engine speed (up to {best:,.0f} games/s on 1 thread via Python) and a sanity check of final scores")]


if __name__ == "__main__":
    for tid, line in fig_x4() + fig_x1():
        print(f"FIG {tid} {line}")
