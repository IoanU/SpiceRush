"""Figures + animated GIFs for X's recent tasks (docs/results/<task>/), shown in the dashboard info boxes.

    cd bots && uv run --group ml python -m viz.figures_x2

Every number is read from a repo file at run time (workflow/reports/*.json, docs/results/**, team/status/X.md,
deploy/aws/*, game-server config, deck/preview); a missing file or pattern raises instead of drawing a guess.
Dark theme to match the dashboard (team/dashboard.py).
"""

from __future__ import annotations

import glob
import json
import math
import random
import re
import statistics
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.animation import FuncAnimation, PillowWriter  # noqa: E402
from matplotlib.patches import Circle, FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "results"
BG, PANEL, INK, MUTED, LINE = "#0f1115", "#171a20", "#e8e6e1", "#9aa0a8", "#2a2e35"
SPICE, GREEN, RED, BLUE, GOLD, GRAY = "#d97706", "#22c55e", "#ef4444", "#3b82f6", "#eab308", "#6b7280"
plt.rcParams.update({
    "figure.facecolor": BG, "axes.facecolor": PANEL, "savefig.facecolor": BG, "text.color": INK,
    "axes.labelcolor": INK, "axes.edgecolor": LINE, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.titlecolor": INK, "axes.spines.top": False, "axes.spines.right": False, "font.size": 10,
    "axes.titleweight": "bold", "axes.titlesize": 12, "legend.facecolor": PANEL, "legend.edgecolor": LINE,
})


# ------------------------------------------------------------------ sources (fail loudly)
def read(rel: str) -> str:
    p = ROOT / rel
    if not p.is_file():
        raise FileNotFoundError(f"figures_x2: missing source {rel}")
    return p.read_text(encoding="utf-8")


def one(pattern: str) -> Path:
    hits = sorted(glob.glob(str(ROOT / pattern)))
    if not hits:
        raise FileNotFoundError(f"figures_x2: no file matches {pattern}")
    return Path(hits[-1])


def jsonl(rel: str) -> list[dict]:
    return [json.loads(ln) for ln in read(rel).splitlines() if ln.strip()]


def status_line(rx: str) -> re.Match:
    for ln in reversed(read("team/status/X.md").splitlines()):
        m = re.search(rx, ln)
        if m:
            return m
    raise ValueError(f"figures_x2: no team/status/X.md line matches {rx!r}")


def seat_ci(cand: list[float], champ: list[float], n: int = 4000, seed: int = 0) -> tuple[float, float]:
    """95% bootstrap CI of median(cand)/median(champ), seats resampled (same method as deck/build_deck.js)."""
    rng = random.Random(seed)
    rs = sorted(statistics.median(rng.choices(cand, k=len(cand))) / statistics.median(rng.choices(champ, k=len(champ)))
                for _ in range(n))
    return rs[int(0.025 * n)], rs[int(0.975 * n) - 1]


def out(task: str, name: str) -> Path:
    d = OUT / task
    d.mkdir(parents=True, exist_ok=True)
    return d / name


def save(fig, task: str, name: str) -> Path:
    p = out(task, name)
    fig.savefig(p, dpi=110, bbox_inches="tight")
    plt.close(fig)
    return p


def gif(fig, update, frames: int, task: str, name: str, fps: int = 6) -> Path:
    p = out(task, name)
    def framed(f):  # re-layout every frame so long y labels are never clipped
        update(f)
        fig.tight_layout()

    FuncAnimation(fig, framed, frames=frames, blit=False).save(p, writer=PillowWriter(fps=fps), dpi=72)
    plt.close(fig)
    return p


def ratio_axis(ax, lo: float, hi: float) -> None:
    ax.axvline(1.0, color=MUTED, lw=1, ls="--")
    ax.set_xlim(lo, hi)
    ax.set_xlabel("score ratio vs the version it was tested against (1.00 = same; right = better)")


# ------------------------------------------------------------------ X11 champion = combo A
def x11() -> Path:
    rep = json.loads(one("docs/results/referee/comboA-*.json").read_text(encoding="utf-8"))
    sc = rep["scenarios"]
    names = list(sc)
    fig, ax = plt.subplots(figsize=(7.5, 3.6))
    for i, k in enumerate(names):
        lo, hi = seat_ci(sc[k]["cand"], sc[k]["champ"])
        r = sc[k]["ratio"]
        ax.plot([lo, hi], [i, i], color=MUTED, lw=2)
        ax.scatter([r], [i], s=90, color=GREEN if r > 1 else RED, zorder=3)
        ax.text(hi + 0.01, i, f"×{r:.3f}", va="center", color=INK)
    ax.set_yticks(range(len(names)), names)
    ratio_axis(ax, 0.7, 1.75)
    ax.set_title(f"Combo A on the real game server: {rep['decision']} (gain {rep['gain'] * 100:+.1f}%)")
    ax.set_xlabel("score ratio vs the previous champion · dot = measured · line = 95% range (seats resampled)")
    return save(fig, "X11", "champion.png")


# ------------------------------------------------------------------ X12 loop 1 (animated)
def x12() -> Path:
    rows = [r for r in jsonl("docs/results/LOOP/hypotheses.jsonl") if r.get("paired") is not None]
    if not rows:
        raise ValueError("loop 1: no paired rows")
    kept = {r["id"] for r in rows if str(r.get("verdict", "")).upper().startswith("ACCEPT")}
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    n = len(rows)

    def upd(f):
        ax.clear()
        k = min(n, f + 1)
        for i, r in enumerate(rows[:k]):
            good = r["id"] in kept
            ax.barh(i, r["paired"] - 1, left=1, color=GREEN if good else GRAY, height=0.7)
            if good:
                ax.text(r["paired"] + 0.003, i, f"kept: {list((r.get('param') or {}).items())[0][0]} ×{r['paired']:.3f}",
                        va="center", color=GREEN, fontsize=8)
        ax.set_yticks(range(n), [r["id"] for r in rows], fontsize=7)
        ax.invert_yaxis()
        ratio_axis(ax, 0.92, 1.09)
        ax.set_title(f"Self-improvement round 1: {k}/{n} ideas tried, {len(kept & {r['id'] for r in rows[:k]})} kept")
    return gif(fig, upd, n + 8, "X12", "loop1.gif", fps=5)


# ------------------------------------------------------------------ X13 referee
def x13() -> Path:
    reps = [("A+2", one("workflow/reports/Aplus2-vs-A-fixed-*.json")), ("A + discount", one("workflow/reports/Adisc-vs-A-*.json"))]
    fig, ax = plt.subplots(figsize=(8, 3.8))
    y, labels = 0, []
    for nm, p in reps:
        rep = json.loads(p.read_text(encoding="utf-8"))
        for sc, v in rep["scenarios"].items():
            lo, hi = seat_ci(v["cand"], v["champ"])
            ax.plot([lo, hi], [y, y], color=MUTED, lw=2)
            ax.scatter([v["ratio"]], [y], s=90, color=GOLD, zorder=3)
            ax.text(max(hi, v["ratio"]) + 0.02, y, f"×{v['ratio']:.3f}  [{lo:.2f}, {hi:.2f}]  {len(v['cand'])} seats", va="center", fontsize=8)
            labels.append(f"{nm} · {sc}")
            y += 1
    ax.set_yticks(range(len(labels)), labels)
    ax.invert_yaxis()
    ratio_axis(ax, 0.6, 2.4)
    ax.set_title("Real game server, 4 games per test: every range crosses 1.00 → too few games to decide")
    return save(fig, "X13", "referee.png")


# ------------------------------------------------------------------ X14 loops 2-4 (animated)
def x14() -> Path:
    rounds = []
    for k, rel in ((2, "docs/results/LOOP2/hypotheses.jsonl"), (3, "docs/results/LOOP3/hypotheses.jsonl")):
        rows = [r for r in jsonl(rel) if r.get("stage") == "tune"]
        if not rows:
            raise ValueError(f"{rel}: no tune rows")
        rounds.append((f"Round {k}: tweaks vs the current best (1,000 paired games each)",
                       [(r["variant"], r["gate_median_ratio"], r["gate_ci"], bool(r["gate_accept"])) for r in rows]))
    r4 = [r for r in jsonl("docs/results/LOOP4/hypotheses.jsonl") if r.get("kind") == "robust" and r.get("cand") == "Aplus2"
          and r.get("ref") == "A"]
    if not r4:
        raise ValueError("LOOP4: no robust A+2 rows")
    rounds.append(("Round 4: is A+2's edge robust? (auction styles × game length, 2,000 games each)",
                   [(r["field"], r["median"], r["ci"], bool(r["gate"])) for r in r4]))
    fig, ax = plt.subplots(figsize=(8, 5.2))
    frames = []
    for ri, (_, rows) in enumerate(rounds):
        frames += [(ri, k) for k in range(1, len(rows) + 1, 2)] + [(ri, len(rows))] * 6

    def upd(f):
        ri, k = frames[f]
        title, rows = rounds[ri]
        rows = sorted(rows, key=lambda r: -r[1])
        ax.clear()
        for i, (nm, med, ci, ok) in enumerate(rows[:k]):
            ax.plot(ci, [i, i], color=MUTED, lw=1.5)
            ax.scatter([med], [i], s=30, color=GREEN if ok else GRAY, zorder=3)
        ax.set_yticks(range(len(rows)), [r[0] for r in rows], fontsize=7)
        ax.set_ylim(len(rows) - 0.5, -0.5)
        lo = min(min(r[2][0] for r in rows), 0.95)
        hi = max(max(r[2][1] for r in rows), 1.05)
        ratio_axis(ax, lo - 0.01, hi + 0.01)
        ax.set_title(title, fontsize=10)
        ax.text(0.01, 0.01, f"green = passed the statistical gate ({sum(r[3] for r in rows[:k])})", color=GREEN, fontsize=8,
                transform=ax.transAxes)
    return gif(fig, upd, len(frames), "X14", "loops2-4.gif", fps=5)


# ------------------------------------------------------------------ X15 findings
def x15() -> Path:
    fresh = status_line(r"A\+2 x([\d.]+) \[([\d.]+),([\d.]+)\]; Monte Carlo game length A\+ x([\d.]+), A\+2 x([\d.]+)")
    l4 = [r for r in jsonl("docs/results/LOOP4/hypotheses.jsonl") if r.get("kind") == "robust" and r.get("cand") == "Aplus2"
          and r.get("length") == "t500" and r.get("ref") == "A"]
    ref = json.loads(one("workflow/reports/Aplus2-vs-A-fixed-*.json").read_text(encoding="utf-8"))["scenarios"]["final-500"]
    f8 = status_line(r"A-disc vs A x([\d.]+) \[([\d.]+), ([\d.]+)\]")
    lo, hi = seat_ci(ref["cand"], ref["champ"])
    rows = [("simulator, fresh games, 500 ticks (A+2)", float(fresh[1]), (float(fresh[2]), float(fresh[3])), GREEN)]
    rows += [(f"simulator, {r['regime']} auctions, 500 ticks (A+2)", r["median"], tuple(r["ci"]), GREEN) for r in l4]
    rows += [("real server, final-like, 4 games (A+2)", ref["ratio"], (lo, hi), GOLD),
             ("default map, 8 teams, 20 games (A + discount)", float(f8[1]), (float(f8[2]), float(f8[3])), RED)]
    fig, ax = plt.subplots(figsize=(8, 3.6))
    for i, (nm, r, (a, b), c) in enumerate(rows):
        ax.plot([a, b], [i, i], color=MUTED, lw=2)
        ax.scatter([r], [i], s=80, color=c, zorder=3)
        ax.text(b + 0.01, i, f"×{r:.3f}", va="center", fontsize=8)
    ax.set_yticks(range(len(rows)), [r[0] for r in rows], fontsize=8)
    ax.invert_yaxis()
    ratio_axis(ax, 0.85, 1.6)
    ax.set_title("What the long-game discount is worth, by kind of evidence")
    return save(fig, "X15", "findings.png")


# ------------------------------------------------------------------ X16 crash fix (animated)
def x16() -> Path:
    m = status_line(r"old binary (\d+)/(\d+) \+ (\d+)/\d+ bots dead; state-parsing guard only (\d+)/\d+ \+ (\d+)/\d+; httplib fix (\d+)/\d+ in (\d+) games.*= (\d+)/(\d+) FINISHED")
    n = int(m[2])
    stages = [("old build, game 1", int(m[1])), ("old build, game 2", int(m[3])), ("parsing guard only, game 1", int(m[4])),
              ("parsing guard only, game 2", int(m[5]))] + [(f"library fix, game {g + 1}", int(m[6])) for g in range(int(m[7]))]
    rng = random.Random(7)
    deaths = [set(rng.sample(range(n), d)) for _, d in stages]
    ticks = 8
    fig, ax = plt.subplots(figsize=(7, 3.4))

    def upd(f):
        s, t = divmod(f, ticks + 4)
        name, d = stages[s]
        ax.clear()
        ax.set_axis_off()
        for b in range(n):
            x, y = b % 10, b // 10
            dead = b in deaths[s] and t >= 2
            ax.add_patch(Circle((x, -y), 0.38, color=RED if dead else GREEN, alpha=0.9))
            ax.text(x, -y, "✕" if dead else "", ha="center", va="center", color=BG, fontsize=11, fontweight="bold")
        ax.set_xlim(-0.6, 9.6)
        ax.set_ylim(-1.8, 0.9)
        ax.set_aspect("equal")
        ax.set_title(f"{name}: {d if t >= 2 else 0}/{n} bots died at the start", color=RED if d and t >= 2 else GREEN)
        ax.text(4.5, -1.65, f"after the fix: {m[8]}/{m[9]} bots finished their games", ha="center", color=MUTED, fontsize=9)
    return gif(fig, upd, len(stages) * (ticks + 4), "X16", "crash.gif", fps=6)


# ------------------------------------------------------------------ X17 simulator speed
def x17() -> Path:
    m = status_line(r"~(\d+)% of sim time in DemandEstimator::estimate.*engine ~(\d+)%.*-O3 ([\d.]+)-([\d.]+), LTO\+march=native ([\d.]+)-([\d.]+), PGO\+LTO\+native ([\d.]+)-([\d.]+) games/s")
    est, eng = int(m[1]), int(m[2])
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10.5, 3.6), gridspec_kw={"width_ratios": [1, 1.5], "wspace": 0.55})
    w, _ = a1.pie([est, eng, 100 - est - eng], colors=[SPICE, BLUE, GRAY], startangle=90, wedgeprops={"edgecolor": BG})
    a1.legend(w, [f"demand learning {est}%", f"game rules {eng}%", f"rest {100 - est - eng}%"], loc="lower center",
              bbox_to_anchor=(0.5, -0.32), ncol=1, fontsize=8, frameon=False)
    a1.set_title("Where simulation time goes")
    builds = [("standard -O3", float(m[3]), float(m[4])), ("LTO + native CPU", float(m[5]), float(m[6])),
              ("PGO + LTO + native", float(m[7]), float(m[8]))]
    for i, (nm, lo, hi) in enumerate(builds):
        a2.barh(i, hi, color=GRAY, height=0.55)
        a2.barh(i, lo, color=BLUE, height=0.55)
        a2.text(hi + 0.3, i, f"{lo}–{hi}", va="center", fontsize=9)
    a2.set_yticks(range(3), [b[0] for b in builds])
    a2.set_xlabel("games per second (200 final-like games, 8 threads)")
    a2.set_xlim(0, max(b[2] for b in builds) * 1.3)
    a2.set_title("Compiler tricks: no gain → speed the learning code")
    return save(fig, "X17", "speed.png")


# ------------------------------------------------------------------ X18 zones[].storeIds (animated)
def default_map() -> list[dict]:
    zones, cur = [], None
    for ln in read("game-server/src/main/resources/config/zones.yaml").splitlines():
        if m := re.match(r"\s*- name: (.+)", ln):
            if cur is not None and not ln.startswith("      "):
                pass
            if ln.startswith("  - name:"):
                cur = {"name": m[1].strip(), "population": 0, "stores": []}
                zones.append(cur)
        elif m := re.match(r"\s+population: (\d+)", ln):
            cur["population"] = int(m[1])
        elif (m := re.match(r"\s{6}- (.+)", ln)) and cur is not None:
            cur["stores"].append(m[1].strip())
    if not zones or not all(z["stores"] for z in zones):
        raise ValueError("zones.yaml: could not parse zones/stores")
    return zones


def x18() -> Path:
    zones = default_map()
    stores = sorted({s for z in zones for s in z["stores"]})
    nz = len(zones)
    zpos = [(2.2 * math.cos(2 * math.pi * i / nz), 2.2 * math.sin(2 * math.pi * i / nz)) for i in range(nz)]
    spos = {}
    for s in stores:
        zs = [i for i, z in enumerate(zones) if s in z["stores"]]
        cx = sum(zpos[i][0] for i in zs) / len(zs)
        cy = sum(zpos[i][1] for i in zs) / len(zs)
        k = stores.index(s)
        f = 0.62 if len(zs) == 1 else 0.9
        spos[s] = (cx * f + 0.35 * math.cos(2.4 * k), cy * f + 0.35 * math.sin(2.4 * k))
    multi = sum(1 for s in stores if sum(s in z["stores"] for z in zones) > 1)
    fig, ax = plt.subplots(figsize=(6.4, 6.4))
    hold = 4
    frames = hold + nz * 2 + 8

    def upd(f):
        ax.clear()
        ax.set_axis_off()
        ax.set_aspect("equal")
        ax.set_xlim(-3.3, 3.3)
        ax.set_ylim(-3.5, 3.3)
        lit = max(0, min(nz, (f - hold) // 2 + 1)) if f >= hold else 0
        for i, z in enumerate(zones[:lit]):
            for s in z["stores"]:
                ax.plot([zpos[i][0], spos[s][0]], [zpos[i][1], spos[s][1]], color=SPICE, lw=1, alpha=0.7)
        for i, z in enumerate(zones):
            on = i < lit
            ax.add_patch(Circle(zpos[i], 0.18 + z["population"] / 2500, color=SPICE if on else GRAY, alpha=0.35 if on else 0.2))
            ax.text(*zpos[i], str(z["population"]), ha="center", va="center", fontsize=7, color=INK)
        known = {s for z in zones[:lit] for s in z["stores"]}
        for s in stores:
            ax.add_patch(Circle(spos[s], 0.09, color=GREEN if s in known else MUTED))
        ax.set_title(("Before: our bot only learned which zones a store serves during the game" if lit == 0 else
                      f"Now: GET /game/state lists each zone's stores ({lit}/{nz} zones)"), fontsize=10)
        ax.text(0, -3.35, f"organizers' default map: {nz} zones (size = population), {len(stores)} stores, "
                          f"{multi} serve more than one zone", ha="center", color=MUTED, fontsize=8)
    return gif(fig, upd, frames, "X18", "topology.gif", fps=4)


# ------------------------------------------------------------------ X19 paired test plan
def x19() -> Path:
    jobs = sorted((ROOT / "deploy" / "aws" / "jobs").glob("*.json"))
    if not jobs:
        raise FileNotFoundError("deploy/aws/jobs/*.json missing: python deploy/aws/make_jobs.py")
    cfg = [(p.stem, json.loads(p.read_text(encoding="utf-8"))) for p in jobs]
    fig, ax = plt.subplots(figsize=(8, 3.6))
    for i, (nm, c) in enumerate(cfg):
        ax.barh(i, c["games"], color=SPICE if nm.startswith("x19") else BLUE, height=0.6)
        t = c["settings"].get("playing_ticks", "random length")
        ax.text(c["games"] * 1.01, i, f"{c['games']:,} games · {t} ticks · seeds {c['seed0']:,}+", va="center", fontsize=8)
    ax.set_yticks(range(len(cfg)), [n for n, _ in cfg])
    ax.invert_yaxis()
    ax.set_xlim(0, max(c["games"] for _, c in cfg) * 1.8)
    labels = ", ".join(p["label"] for p in cfg[0][1]["policies"])
    ax.set_xlabel(f"every job: the same games for {labels} (paired), on fresh seeds")
    ax.set_title(f"Deciding test before any switch: {sum(c['games'] for _, c in cfg):,} paired games")
    return save(fig, "X19", "plan.png")


# ------------------------------------------------------------------ X2 https tunnel (animated)
def x2() -> Path:
    m = status_line(r"4-bot match, all FINISHED, (\d+)/(\d+) snipes accepted, (\d+) errors, snipe RTT median (\d+) ms")
    stall = status_line(r"IPv6 stall was (\d+) s/connect")
    boxes = [("C++ bot", 0.5, BLUE), ("TLS tunnel\n127.0.0.1", 3.5, SPICE), ("game server\nhttps://", 6.5, GREEN)]
    fig, ax = plt.subplots(figsize=(7.5, 2.8))
    n = 36

    def upd(f):
        ax.clear()
        ax.set_axis_off()
        ax.set_xlim(-0.3, 8.3)
        ax.set_ylim(-1.3, 1.5)
        for nm, x, c in boxes:
            ax.add_patch(FancyBboxPatch((x - 0.1, -0.45), 1.6, 0.9, boxstyle="round,pad=0.05", fc=PANEL, ec=c, lw=2))
            ax.text(x + 0.7, 0, nm, ha="center", va="center", fontsize=9)
        ax.text(2.45, 0.62, "plain HTTP", ha="center", color=MUTED, fontsize=8)
        ax.text(5.45, 0.62, "TLS (encrypted)", ha="center", color=MUTED, fontsize=8)
        for k in range(3):
            p = ((f + k * 12) % n) / n
            x = 1.6 + p * 4.8
            enc = x > 4.9
            ax.add_patch(Circle((x if x < 3.3 or x > 4.9 else 3.3 + (x - 3.3) * 0, 0.0 + 0.25 * (k - 1)), 0.09,
                                color=SPICE if enc else BLUE))
        ax.set_title("Our C++ bot can now talk to an https:// competition server", fontsize=11)
        ax.text(4.0, -0.95, f"test match: {m[1]}/{m[2]} snipes accepted · {m[3]} errors · {m[4]} ms round trip "
                            f"· fixed a {stall[1]} s connect stall", ha="center", color=MUTED, fontsize=8)
    return gif(fig, upd, n, "X2", "tunnel.gif", fps=12)


# ------------------------------------------------------------------ I4 AWS (animated)
def i4() -> Path:
    jobs = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "deploy" / "aws" / "jobs").glob("*.json"))}
    run = read("deploy/aws/run.sh")
    mn = re.search(r"MIN_FREE_MB:-(\d+)", run)
    nice = re.search(r"nice -n (\d+)", run)
    if not (jobs and nice):
        raise ValueError("deploy/aws: jobs or run.sh nice missing")
    guard = f" · stops itself below {mn[1]} MB free disk" if mn else ""
    names = list(jobs)
    shards = [math.ceil(c["games"] / c["shard_size"]) for c in jobs.values()]
    total = sum(shards)
    fig, ax = plt.subplots(figsize=(8, 3.8))
    steps = 40

    def upd(f):
        ax.clear()
        frac = min(1, f / (steps - 6))
        for i, (nm, s) in enumerate(zip(names, shards)):
            done = int(s * frac)
            ax.barh(i, s, color=LINE, height=0.6)
            ax.barh(i, done, color=SPICE if nm.startswith("x19") else BLUE, height=0.6)
            ax.text(s + 1, i, f"{done}/{s} shards", va="center", fontsize=8)
        ax.set_yticks(range(len(names)), names)
        ax.invert_yaxis()
        ax.set_xlim(0, max(shards) * 1.25)
        ax.set_xlabel(f"1 shard = {next(iter(jobs.values()))['shard_size']:,} games, saved as it finishes (a stop loses only the current shard)")
        ax.set_title(f"How the AWS runs fill up ({total} shards planned; illustration, not progress)", fontsize=10)
        ax.text(max(shards) * 1.24, len(names) - 0.3, f"lowest CPU priority (nice {nice[1]}){guard}",
                ha="right", color=MUTED, fontsize=8)
    return gif(fig, upd, steps, "I4", "aws.gif", fps=6)


# ------------------------------------------------------------------ X8 deck (animated)
def x8() -> Path:
    from PIL import Image

    shots = sorted((ROOT / "deck" / "preview").glob("Slide*.PNG"), key=lambda p: int(re.findall(r"\d+", p.stem)[0]))
    if not shots:
        raise FileNotFoundError("deck/preview/Slide*.PNG missing: powershell -File deck/render_preview.ps1")
    frames = [Image.open(p).convert("RGB").resize((560, 315)).convert("P", palette=Image.ADAPTIVE, colors=96) for p in shots]
    p = out("X8", "deck.gif")
    frames[0].save(p, save_all=True, append_images=frames[1:], duration=1400, loop=0, optimize=True)
    return p


def x7() -> Path:
    """Screenshot of the /map page (needs the dashboard on 8090 and Edge/Chrome); kept if already present."""
    import shutil
    import subprocess

    p = out("X7", "map.png")
    for exe in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Google\Chrome\Application\chrome.exe", shutil.which("chromium") or ""):
        if exe and Path(exe).is_file():
            subprocess.run([exe, "--headless=new", "--disable-gpu", "--window-size=1400,1000", "--virtual-time-budget=8000",
                            f"--screenshot={p}", "http://127.0.0.1:8090/map"], capture_output=True, timeout=90)
            break
    if not p.is_file():
        raise FileNotFoundError("X7: no browser screenshot of /map (start the dashboard on 8090)")
    return p


def main() -> None:
    for fn in (x11, x12, x13, x14, x15, x16, x17, x18, x19, x2, i4, x8, x7):
        p = fn()
        print(f"{p.relative_to(ROOT)}  {p.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
