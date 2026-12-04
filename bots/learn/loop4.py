"""LOOP4: robustness of A+2 (auction regime, rival strength) + new hypotheses, on the X3 batch runner.

Every field: Las Vegas maps (13-14 players, 39-42 stores), Monte Carlo hidden settings, 20 teams,
2 stores/team, SEQUENTIAL. Regimes (MATEI M7, bots/learn/compare.py): "cap" = sim default (rivals bid up
to their caps), "sniper" = every seat wrapped in the sniper policy (last-second bidding, like live),
"mixed" = zoo_go / zoo_aggressive keep bidding early, everyone else snipes. Judged with learn.gates.

    uv run python -m learn.loop4 robust     # regimes x {500, MC length}
    uv run python -m learn.loop4 rivals     # 10 / 15 zoo seats, field of combo-A copies
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from learn.gates import gate
from sim.load import load_rows

REPO = Path(__file__).resolve().parents[2]
SPICESIM = REPO / "engine" / "build" / ("spicesim.exe" if sys.platform == "win32" else "spicesim")
OUT = REPO / "data" / "loop4"
LOG = REPO / "docs" / "results" / "LOOP4" / "hypotheses.jsonl"
THREADS = 8  # a live referee shares the machine
ZOO = ["zoo_aggressive", "zoo_passive", "zoo_undercut", "zoo_premium", "zoo_go", "zoo_random"]
EARLY = {"zoo_go", "zoo_aggressive"}

A = json.loads((REPO / "workflow" / "champion.json").read_text(encoding="utf-8"))["params"]
A_PLUS = {**A, "price_discount_long": 4, "max_supplier_premium": 6}
A_PLUS2 = json.loads((REPO / "docs/results/LOOP2/a_plus2.json").read_text(encoding="utf-8"))["params"]


def wrap(name: str, params: dict | None, regime: str) -> dict:
    """Policy spec in the given auction regime (the sniper wrapper keeps the inner policy's decisions)."""
    if regime == "cap" or (regime == "mixed" and name in EARLY):
        return {"name": name, "params": params or {}}
    return {"name": "sniper", "params": {"inner": name, "inner_params": params or {}}}


def ours(regime: str, extra: dict | None = None) -> list[dict]:
    pols = [("baseline", "baseline", {}), ("A", "auction_a1", A), ("Aplus", "auction_a1", A_PLUS),
            ("Aplus2", "auction_a1", A_PLUS2)]
    for label, params in (extra or {}).items():
        pols.append((label, "auction_a1", params))
    return [{"label": lab, **wrap(n, p, regime)} for lab, n, p in pols]


def config(games: int, seed0: int, regime: str, ticks: int | None, *, our_seats: int = 15, zoo_seats: int = 5,
           zoo: list | None = None, extra: dict | None = None) -> dict:
    settings = {"max_stores_per_team": 2, "auction": "SEQUENTIAL"}
    if ticks:
        settings["playing_ticks"] = ticks
    zoo_specs = zoo if zoo is not None else [{"label": z, **wrap(z, {}, regime)} for z in ZOO]
    return {"games": games, "seed0": seed0, "shard_size": 500, "threads": THREADS,
            "map": {"generate_players": [13, 14]}, "sample_settings": True, "settings": settings,
            "policies": ours(regime, extra), "seats": our_seats, "rotate": True, "zoo": zoo_specs,
            "zoo_seats": zoo_seats}


def run(name: str, cfg: dict) -> list[dict]:
    out = OUT / name
    out.mkdir(parents=True, exist_ok=True)
    (out.parent / f"{name}.json").write_text(json.dumps(cfg), encoding="utf-8")
    subprocess.run([str(SPICESIM), "batch", str(out.parent / f"{name}.json"), str(out)], check=True,
                   stdout=subprocess.DEVNULL)
    return load_rows(out)


def judge(rows, field: str, pairs, **meta) -> list[dict]:
    res = []
    for cand, ref in pairs:
        g = gate(rows, cand, ref, "baseline")
        r = {"field": field, "cand": cand, "ref": ref, "games": g.games, "median": round(g.median_ratio, 4),
             "ci": [round(g.ci_low, 4), round(g.ci_high, 4)], "sign_p": float(f"{g.sign_p:.3g}"),
             "win_share": round(g.win_share, 4),
             "p10": [None if g.p10_cand is None else round(g.p10_cand, 4),
                     None if g.p10_ref is None else round(g.p10_ref, 4)],
             "zero": [g.zero_cand, g.zero_ref], "gate": g.accept, **meta}
        print(json.dumps(r), flush=True)
        res.append(r)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as fh:
        for r in res:
            fh.write(json.dumps(r) + "\n")
    return res


PAIRS = [("Aplus2", "A"), ("Aplus", "A"), ("Aplus2", "Aplus"), ("A", "baseline")]


def robust(games: int = 2000) -> None:
    for regime in ("cap", "sniper", "mixed"):
        for ticks, tag in ((500, "t500"), (None, "mc")):
            seed = 11_000_001 if ticks else 11_500_001
            rows = run(f"robust-{regime}-{tag}", config(games, seed, regime, ticks))
            judge(rows, f"regime={regime} {tag}", PAIRS, kind="robust", regime=regime, length=tag)


def rivals(games: int = 2000) -> None:
    for zs in (10, 15):
        rows = run(f"rivals-zoo{zs}", config(games, 12_000_001 + zs * 1000, "cap", 500, our_seats=20 - zs, zoo_seats=zs))
        judge(rows, f"zoo seats={zs} t500", PAIRS, kind="rivals", zoo_seats=zs)
    copies = [{"label": "rivalA", "name": "auction_a1", "params": A}]
    for regime in ("cap", "sniper"):
        z = copies if regime == "cap" else [{"label": "rivalA", **wrap("auction_a1", A, "sniper")}]
        rows = run(f"rivals-Acopies-{regime}", config(games, 12_100_001, regime, 500, our_seats=8, zoo_seats=12, zoo=z))
        judge(rows, f"12 combo-A rivals, regime={regime} t500", PAIRS, kind="rivals", rivals="A copies", regime=regime)


HYPS = {  # on top of A+2 (frac overrides the 5-credit discount in long games)
    "frac10": {**A_PLUS2, "price_discount_long_frac": 0.10},
    "frac125": {**A_PLUS2, "price_discount_long_frac": 0.125},
    "frac15": {**A_PLUS2, "price_discount_long_frac": 0.15},
    "explore12": {**A_PLUS2, "explore_ticks": 12},
    "reserve20k": {**A_PLUS2, "reserve_cash": 20000},
}


def tune(games: int = 1000, regime: str = "mixed") -> None:
    """S0: every hypothesis vs A+2 in one batch (common random numbers)."""
    rows = run(f"tune-{regime}", config(games, 11_000_001 + 7, regime, 500, extra=HYPS))
    judge(rows, f"tune S0 regime={regime} t500", [(h, "Aplus2") for h in HYPS], kind="tune", stage="S0",
          regime=regime)


def validate(names: str, games: int = 3000, regime: str = "mixed") -> None:
    """S1: the tuning survivors vs A+2, at 500 ticks, Monte Carlo length, 150 and 50 ticks."""
    extra = {n: HYPS[n] for n in names.split(",")}
    for ticks, tag, g in ((500, "t500", games), (None, "mc", games), (150, "t150", games // 2), (50, "t50", games // 2)):
        rows = run(f"validate-{regime}-{tag}", config(g, 12_000_001 + (ticks or 0), regime, ticks, extra=extra))
        judge(rows, f"validate S1 regime={regime} {tag}", [(n, "Aplus2") for n in extra], kind="validate",
              stage="S1", regime=regime, length=tag)


if __name__ == "__main__":
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "validate":
        validate(args[0], *(int(x) for x in args[1:]))
    else:
        {"robust": robust, "rivals": rivals, "tune": tune}[cmd](*(int(x) for x in args))
