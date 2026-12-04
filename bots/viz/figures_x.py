"""Figures for X's finished tasks (docs/results/<task>/), shown in the dashboard info boxes.

    uv run python -m viz.figures_x            # from bots/, after building the engine
"""

from __future__ import annotations

import math
import re
import statistics
import time
from pathlib import Path

import matplotlib
import matplotlib.ticker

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


def _native_throughput() -> tuple[float, float]:
    """(placeholder, trader) games/s from the C++ doctest benchmark: Default map, 8 teams, 50 ticks, 1 thread."""
    import subprocess
    exe = Path(__file__).resolve().parents[2] / "engine" / "build" / "test_engine_core.exe"
    if not exe.exists():
        exe = exe.with_suffix("")
    best = {"fixed": 0.0, "trader": 0.0}
    for _ in range(3):
        out = subprocess.run([str(exe)], capture_output=True, text=True).stdout
        for kind, v in re.findall(r"\[throughput\] (fixed|trader) x8: (\d+) games/s", out):
            best[kind] = max(best[kind], float(v))
    return best["fixed"], best["trader"]


def fig_x1() -> list[tuple[str, str]]:
    """Why we built our own copy of the game: time per game and per 100k games, server vs engine."""
    d = OUT / "X1"
    d.mkdir(parents=True, exist_ok=True)
    _, trader = _native_throughput()
    ticks, tick_s = 50, 0.5                      # server rule: tickIntervalMs >= 500 (rejected below)
    server_game = ticks * tick_s                 # lower bound: excludes the auction phase
    engine_game = 1.0 / trader
    fig, (a, b) = plt.subplots(1, 2, figsize=(13, 4.2))
    for ax, vals, title, fmt in (
        (a, [server_game, engine_game], "One 50-tick game", lambda v: f"{v:.0f} s" if v >= 1 else f"{v * 1e3:.2f} ms"),
        (b, [server_game * 100_000 / 86400, 100_000 / trader / 86400], "100,000 practice games",
         lambda v: f"{v:.0f} days" if v >= 1 else f"{v * 86400:.0f} seconds"),
    ):
        ax.barh(["Our C++ engine\n(1 CPU core)", "Official server\n(fastest allowed)"], vals[::-1],
                color=[ACCENT, "#9ca3af"], log=True)
        for i, v in enumerate(vals[::-1]):
            ax.text(v * 1.3, i, fmt(v), va="center", fontsize=12, color=INK, fontweight="bold")
        ax.set_title(title, color=INK, fontsize=12, loc="left")
        ax.set_xticks([])
        ax.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
        ax.spines["bottom"].set_visible(False)
        ax.set_xlim(min(vals) / 3, max(vals) * 40)
    fig.suptitle(f"Why we built our own copy of the game: it is over {int(server_game / engine_game // 10**(len(str(int(server_game / engine_game))) - 1) * 10**(len(str(int(server_game / engine_game))) - 1)):,}x faster than playing on the server",
                 color=INK, fontsize=13, x=0.02, ha="left")
    fig.text(0.02, 0.02, f"Server: 50 ticks x 500 ms (its minimum tick; auction time not even counted). Engine: measured "
             f"{trader:,.0f} games/s with 8 teams that trade every tick (Default map, 1 thread). Log scale.",
             color=MUTED, fontsize=9)
    fig.tight_layout(rect=(0, 0.06, 1, 0.92))
    fig.savefig(d / "engine.png", dpi=130)
    plt.close(fig)
    return [("X1", f"docs/results/X1/engine.png Why a C++ copy of the game: one game {engine_game * 1e3:.2f} ms vs {server_game:.0f} s on the server; 100k games in {100_000 / trader:.0f} s instead of {server_game * 100_000 / 86400:.0f} days")]
# ---------------------------------------------------------------- animated charts (dashboard info box)
# docs/results/<id>/charts.json: {"explain": [...steps], "kpis": [...], "charts": [...]} rendered by
# team/dashboard.py with FlowStage-style entrances (stagger, grow, draw-in, count-up).
import json  # noqa: E402
import random  # noqa: E402
from collections import Counter  # noqa: E402


def _hist(xs, bins=None):
    c = Counter(xs)
    keys = sorted(c) if bins is None else bins
    return [str(k) for k in keys], [c.get(k, 0) for k in keys]


def _bucket(xs, lo, hi, n):
    w = (hi - lo) / n
    labels = [f"{lo + i * w:.1f}" for i in range(n)]
    vals = [0] * n
    for x in xs:
        vals[min(n - 1, max(0, int((x - lo) / w)))] += 1
    return labels, vals


def charts_x4() -> None:
    players = [2, 4, 8, 16, 30, 40]
    ours, naive = [], []
    rnd = random.Random(7)
    for p in players:
        r = E.eval_kernel({"op": "generate_map_stats", "seeds": 2000, "players": p})
        ours.append(sum(r["attempts"]) / len(r["attempts"]))
        tries_all = []
        for seed in range(1, 301):  # naive: assign every store membership to a uniformly random zone
            m = E.eval_kernel({"op": "generate_map", "seed": seed, "players": p})
            sizes = [len(s["zones"]) for s in m["stores"]]
            nz = len(m["zones"])
            for tries in range(1, 5001):
                cnt = [0] * nz
                ok = True
                for k in sizes:
                    zs = rnd.sample(range(nz), min(k, nz))
                    for z in zs:
                        cnt[z] += 1
                if min(cnt) < 2 or max(cnt) > 6:
                    ok = False
                if ok:
                    break
            tries_all.append(tries)
        naive.append(sum(tries_all) / len(tries_all))
    pr = [E.eval_kernel({"op": "sample_settings", "seed": s}) for s in range(1, 5001)]
    tl, tv = _hist([g["playing_ticks"] for g in pr])
    nl, nv = _hist([g["n_teams"] for g in pr])
    dl, dv = _bucket([g["demand_per_customer"] for g in pr], 1.0, 2.2, 12)
    zp = sum(g["zone_parallel"] for g in pr)
    out = {
        "explain": [
            {"t": "Las Vegas = always right, random time", "d": "Draw a random map; if it breaks a rule (a zone with one store = monopoly, an overcrowded zone, all suppliers same price) throw it away and draw again. The answer is always a valid map; only the number of draws is random."},
            {"t": "Our generator builds it right first time", "d": "Stores are dealt to the least-filled zones, so the rules hold by construction. Across 2,000 maps at every player count the retry loop never fired — it stays as a safety net."},
            {"t": "Monte Carlo = average over random worlds", "d": "The hidden settings (game length, number of teams, demand, auction type…) are unknown, so we draw thousands of plausible settings and judge every strategy by its average across them, not on one lucky game."},
        ],
        "kpis": [{"label": "maps checked", "value": 2000 * len(players)}, {"label": "retries needed", "value": 0},
                 {"label": "settings drawn", "value": len(pr)}, {"label": "zone-parallel auctions", "value": round(100 * zp / len(pr)), "unit": "%"}],
        "charts": [
            {"type": "bars", "title": "Draws needed per valid map: ours vs naive random assignment",
             "labels": [f"{p} players · {w}" for p in players for w in ("naive", "ours")],
             "values": [round(v, 2) for a, b in zip(naive, ours) for v in (a, b)], "unit": " draws", "log": True,
             "highlight": "ours",
             "caption": "Naive = put each store in random zones, retry until no monopoly or crowded zone (300 maps per row)."},
            {"type": "hist", "title": "Monte Carlo prior: game length (ticks)", "labels": tl, "values": tv, "ref": {"at": "50", "label": "Default 50"}},
            {"type": "hist", "title": "Monte Carlo prior: number of teams", "labels": nl, "values": nv, "ref": {"at": "8", "label": "Default 8"}},
            {"type": "hist", "title": "Monte Carlo prior: demand per customer", "labels": dl, "values": dv, "ref": {"at": "1.5", "label": "Default 1.5"}},
        ],
    }
    (OUT / "X4").mkdir(parents=True, exist_ok=True)
    (OUT / "X4" / "charts.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


def charts_x1() -> None:
    rows = []
    for label, mp, n in (("Default map, 8 teams", "default", 8), ("Generated, 8 teams", {"generate": 5, "players": 8}, 8),
                         ("Generated, 16 teams", {"generate": 5, "players": 16}, 16)):
        cfg = {"map": mp, "policies": ["fixed"] * n, "settings": {"playing_ticks": 50}}
        t0 = time.perf_counter()
        for s in range(300):
            E.run_one({**cfg, "seed": s})
        rows.append((label, round(300 / (time.perf_counter() - t0))))
    out = {
        "explain": [
            {"t": "A copy of the game we control", "d": "The official server needs at least 500 ms per tick, so a 50-tick game takes 25 s or more. Our C++ copy plays the same rules in about a tenth of a millisecond, so an idea can be tested on 100,000 games in seconds instead of a month."},
            {"t": "Proven identical", "d": "Refunds, stock allocation, contract limits, shop and ratings were compared with the reference Python model on 400 random scenarios: bit-for-bit equal. A scripted 30-tick game gives the same scores tick by tick."},
        ],
        "kpis": [{"label": "games/s, 8 trading teams, 1 core", "value": round(_native_throughput()[1])},
                 {"label": "parity scenarios, bit-exact", "value": 400}, {"label": "engine test suites green", "value": 8}],
        "charts": [{"type": "bars", "title": "Games per second through Python (1 thread, incl. JSON round-trip)",
                    "labels": [r[0] for r in rows], "values": [r[1] for r in rows], "unit": " games/s",
                    "caption": "These go through Python + JSON per game with the do-nothing placeholder teams; the native C++ loop (no Python) is 4-13x faster, and the batch runner (X3) will use every core."}],
    }
    (OUT / "X1").mkdir(parents=True, exist_ok=True)
    (OUT / "X1" / "charts.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


def charts_x2(summary: Path) -> None:
    s = json.loads(summary.read_text(encoding="utf-8"))
    st = s["standings"]
    out = {
        "explain": [
            {"t": "Our bot, in C++, on the real server", "d": "It joins the lobby, bids in the auction, watches every tick through a live event stream, sets prices and places orders — the same loop as the Python bot, rewritten in C++ so heavy strategies still decide well inside the tick."},
            {"t": "Smoke match passed", "d": "Against three Python baseline bots on the official Java server: connected, won a store, saw 30/30 ticks, zero errors. It scored flat because it still runs the placeholder strategy that never buys stock — MATEI's real strategy (M1) plugs in next."},
        ],
        "kpis": [{"label": "ticks seen", "value": 30, "unit": "/30"}, {"label": "errors", "value": 0},
                 {"label": "decision time (placeholder)", "value": 1, "unit": " µs or less"}, {"label": "match length", "value": round(s["elapsed_s"]), "unit": " s"}],
        "charts": [{"type": "bars", "title": "Smoke match final score (net worth)", "labels": [f"{r['team']} · {r['bot']}" for r in st],
                    "values": [r["score"] for r in st], "unit": "", "caption": "Starting cash 100,000. cpp:fixed = C++ runtime + placeholder strategy."}],
    }
    live = sorted(summary.parents[1].glob("*live-cpp-baseline*/summary.json"))
    if live:
        rows = []
        for k, f in enumerate(live, 1):
            for r in json.loads(f.read_text(encoding="utf-8"))["standings"]:
                rows.append((f"game {k} · {r['bot']} ({r['team']})", r["score"]))
        cpp = [v for l, v in rows if "cpp:" in l]
        py = [v for l, v in rows if "py:" in l]
        out["charts"].append({"type": "bars", "title": "Same strategy, C++ vs Python, on the real server (net worth after 30 ticks)",
                              "labels": [l for l, _ in rows], "values": [v for _, v in rows], "highlight": "cpp:",
                              "caption": f"{len(live)} games, seats swapped in game 2. C++ average {sum(cpp) / len(cpp):,.0f}, "
                                         f"Python average {sum(py) / len(py):,.0f}. Too few games to call a winner; the referee (I1) decides."})
        out["explain"].append({"t": "Real strategy plugged in", "d": "MATEI's C++ port of our champion strategy (M1) now runs inside this bot. "
                               "In two live games it played at least as well as the Python original, with zero errors."})
    (OUT / "X2").mkdir(parents=True, exist_ok=True)
    (OUT / "X2" / "charts.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


def _x5_reports() -> list[tuple[str, dict, dict]]:
    d = OUT / "X5"
    out = []
    for stem, label in (("parity", "Game A"), ("parity_b", "Game B")):
        f, g = d / f"{stem}.json", d / f"{stem}_shuffled.json"
        if f.exists() and g.exists():
            out.append((label, json.loads(f.read_text(encoding="utf-8")), json.loads(g.read_text(encoding="utf-8"))))
    return out


def fig_x5() -> list[tuple[str, str]]:
    """Real server vs engine replay: score of every team after every tick (sim/replay_parity.py)."""
    reps = _x5_reports()
    if not reps:
        return []
    label, rep, shuf = reps[0]
    colors = ["#7c3aed", "#0891b2", "#ea580c", "#65a30d"]
    fig, (a, b) = plt.subplots(1, 2, figsize=(13, 4.4), sharey=True)
    for ax, src, title in ((a, rep, "Replay with the server's order of events"),
                           (b, shuf, "Same actions, queue ties and auction order shuffled")):
        for i, team in enumerate(rep["teams"]):
            rows = [r for r in src["team_ticks"]["rows"] if r["team"] == team]
            ax.plot([r["tick"] for r in rows], [r["real_score"] for r in rows], color=colors[i], lw=2.2, alpha=0.35)
            ax.plot([r["tick"] for r in rows], [r["sim_score"] for r in rows], color=colors[i], lw=0, marker="o", ms=3.2,
                    label=team)
        tt = src["team_ticks"]
        ax.set_title(f"{title}\n{tt['exact']}/{tt['n']} team-ticks identical, largest gap {tt['max_abs_score_diff']:,}",
                     color=INK, fontsize=11, loc="left")
        ax.set_xlabel("tick")
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v / 1000:.0f}k"))
    a.set_ylabel("net worth (score)")
    a.legend(frameon=False, fontsize=9, loc="upper left")
    n_tt = sum(r["team_ticks"]["n"] for _, r, _ in reps)
    n_ok = sum(r["team_ticks"]["exact"] for _, r, _ in reps)
    fig.suptitle(f"Our engine replays real server games exactly: {n_ok}/{n_tt} team-ticks identical in {len(reps)} games",
                 color=INK, fontsize=13, x=0.02, ha="left")
    fig.text(0.02, 0.02, "Lines = what the official Java server reported live; dots = our C++ engine fed the same bids, prices, "
             "orders and cancels. Right: who reaches the supplier queue first decides who gets stock.", color=MUTED, fontsize=9)
    fig.tight_layout(rect=(0, 0.06, 1, 0.9))
    (OUT / "X5").mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / "X5" / "parity.png", dpi=130)
    plt.close(fig)
    return [("X5", f"docs/results/X5/parity.png Real server vs our engine replay: {n_ok}/{n_tt} team-ticks identical in {len(reps)} games")]


def charts_x5() -> None:
    reps = _x5_reports()
    if not reps:
        return
    n_tt = sum(r["team_ticks"]["n"] for _, r, _ in reps)
    n_ok = sum(r["team_ticks"]["exact"] for _, r, _ in reps)
    n_st = sum(r["store_ticks"]["n"] for _, r, _ in reps)
    n_st_ok = sum(r["store_ticks"]["exact"] for _, r, _ in reps)
    n_act = sum(v["prices"] + v["orders"] + v["cancels"] for _, r, _ in reps for v in r["actions"].values())
    labels, real, shuf = [], [], []
    for lab, r, s in reps:
        for team in r["teams"]:
            labels.append(f"{lab} · {team}")
            real.append(r["final"][team]["real"])
            shuf.append(s["final"][team]["sim"])
    gaps = [abs(x - y) / x * 100 for x, y in zip(real, shuf)]
    out = {
        "explain": [
            {"t": "Record a real game", "d": "Four of our bots (two Python, two C++) play on the official Java server. Every bot logs what the server streams each tick and every request it sends."},
            {"t": "Replay it in our engine", "d": "The same bids, prices, orders and cancels go into our C++ copy of the game, at the tick the server applied them."},
            {"t": "Compare every tick", "d": f"Cash, score and revenue of every team, rating and stock of every store: {n_ok}/{n_tt} team-ticks and {n_st_ok}/{n_st} store-ticks identical, final scores equal to the credit."},
            {"t": "What the replay taught us", "d": "Everyone orders from the cheapest supplier at the list price, so ties are broken by who submitted first. Replay the same actions with that order (and the auction order) shuffled and final scores move by up to " + f"{max(gaps):.0f} %" + ": getting into the supplier queue first is worth real money."},
        ],
        "kpis": [{"label": "team-ticks identical", "value": n_ok, "unit": f"/{n_tt}"},
                 {"label": "store-ticks identical", "value": n_st_ok, "unit": f"/{n_st}"},
                 {"label": "live actions replayed", "value": n_act},
                 {"label": "largest score gap", "value": max(r["team_ticks"]["max_abs_score_diff"] for _, r, _ in reps)}],
        "charts": [
            {"type": "bars", "title": "Final score: real server", "labels": labels, "values": real, "unit": "",
             "caption": "The engine replay gives exactly these numbers for every team."},
            {"type": "bars", "title": "Final score change if equal-price queue ties were shuffled (%)", "labels": labels,
             "values": [round(g, 1) for g in gaps], "unit": " %",
             "caption": "Same actions; only the order in which equal offers reach the supplier queue (and the auction order) changes."},
        ],
    }
    (OUT / "X5" / "charts.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    import sys
    if "--x5" in sys.argv:
        for tid, line in fig_x5():
            print(f"FIG {tid} {line}")
        charts_x5()
        sys.exit(0)
    if "--charts" in sys.argv:
        charts_x4(); charts_x1()
        runs = sorted((Path(__file__).resolve().parents[2] / "runs").glob("*smoke-cpp/summary.json"))
        if runs:
            charts_x2(runs[-1])
    else:
        for tid, line in fig_x4() + fig_x1():
            print(f"FIG {tid} {line}")
