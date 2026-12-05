"""Paired (common-random-numbers) comparison of a candidate policy against the baseline in the sim.

Game g is played twice with identical map, hidden settings, seed and seats: once with the subject
seats running the baseline, once running the candidate. The other seats form the field.
Shape "final" (default since 2026-12-05, rules R1-R3: 20 teams, 40 stores, SEQUENTIAL, 2 stores/team):
  20 seats on a generated 40-store map (generate_map(seed, 20, stores_per_player=2)), 2 subject seats +
  * zoo  : 18 rival-zoo opponents (3 x each M2 zoo bot)   * self : 18 baselines
  * mix  : 4 research baselines (workflow/opponents.json) + 2 x each zoo bot + 2 baselines
Shape "legacy" (--shape legacy; reproduces session-1 numbers): 8 seats (2 subject + 6), Las Vegas map for
8 players, every 4th game the 24-store Default map. Settings from the Monte Carlo prior in both. Split by game seed: g % 10 < 7 search, else held-out (WORKFLOW_DECISIONS 6.6).

Metrics mirror the referee rule (WORKFLOW_DECISIONS 5.4): median of per-game ratio
candidate/baseline (mean of the subject seats), worst decile, worst game, extra zero-store games.

    uv run python -m learn.compare --cand auction_a1 --games 600 [--params '{"a1_haircut":0.6}']
"""

from __future__ import annotations

import argparse
import json
import os
import random
import statistics
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from sim import engine

ZOO = ["zoo_aggressive", "zoo_passive", "zoo_undercut", "zoo_premium", "zoo_go", "zoo_random"]


def _research() -> list[dict]:
    opp = json.loads((Path(__file__).resolve().parents[2] / "workflow" / "opponents.json").read_text(encoding="utf-8"))
    return [{"name": "baseline", "params": r["params"]} for r in opp.get("research", [])]


FIELDS_LEGACY = {"zoo": ZOO, "self": ["baseline"] * 6}
FIELDS = {  # shape "final": 18 rival seats
    "zoo": ZOO * 3,
    "self": ["baseline"] * 18,
    "mix": None,  # filled lazily from workflow/opponents.json (see field_of)
    "smart9": None, "smart18": None,  # see field_of
}
SHAPES = ("final", "legacy")
# seat-shuffle seed per field: pinned (session 1 used sorted(["self", "zoo"]).index) so new fields never
# re-seat the old ones
FIELD_SEED = {"self": 0, "zoo": 1, "mix": 2, "smart9": 3, "smart18": 4}


def field_of(field: str, shape: str) -> list:
    if shape == "legacy":
        return FIELDS_LEGACY[field]
    if field == "mix":
        return _research() + ZOO * 2 + ["baseline"] * 2
    if field in ("smart9", "smart18"):  # rivals that also select stores and jump-bid (bidding robustness)
        champ = json.loads((Path(__file__).resolve().parents[2] / "workflow" / "champion.json").read_text(encoding="utf-8"))
        smart = {"name": "sniper", "params": {"inner": "auction_a1", "jump": int(os.environ.get("SPICE_SMART_JUMP", 300)),
                                              "inner_params": {**champ["params"], "select_top_mult": 1.5,
                                                               **json.loads(os.environ.get("SPICE_SMART_EXTRA", "{}"))}}}
        return [smart] * 18 if field == "smart18" else [smart] * 9 + ["baseline"] * 5 + ZOO[:4]
    return FIELDS[field]
N_SUBJECT = 2


REGIME = {"name": "cap"}  # "cap" = sim default; "sniper" = every seat wrapped (live last-second bidding)


EARLY_BIDDERS = {"zoo_go", "zoo_aggressive"}  # "mixed": these keep bidding visibly / up to their caps


def regime_spec(spec, regime: str):
    if regime not in ("sniper", "mixed"):
        return spec
    name, params = (spec, {}) if isinstance(spec, str) else (spec["name"], spec.get("params", {}))
    if name == "sniper":  # already wrapped (e.g. a jump-bid candidate)
        return spec
    if regime == "mixed" and name in EARLY_BIDDERS:
        return spec
    return {"name": "sniper", "params": {"inner": name, "inner_params": params}}


OVERRIDE: dict = {}  # --override: fixed hidden settings on top of the sampled ones (sensitivity runs)


def _settings(g: int) -> dict:
    st = engine.eval_kernel({"op": "sample_settings", "seed": g})
    s = {k: st[k] for k in ("playing_ticks", "max_stores_per_team", "demand_per_customer", "elasticity_k",
                            "cancel_penalty_pct", "initial_rating")}
    s["auction"] = "ZONE_PARALLEL" if st["zone_parallel"] else "SEQUENTIAL"
    s.update(OVERRIDE)
    return s


def _map(g: int, players: int, shape: str = "final"):
    if shape == "legacy" and g % 4 == 0:
        return "default"
    return engine.eval_kernel({"op": "generate_map", "seed": g, "players": players, "stores_per_player": 2})


TRUE_VALUE = "TRUE"  # param value replaced per game by the true hidden setting (e.g. playing_ticks: "TRUE")


def resolve_true(spec, settings: dict):
    """{"playing_ticks": "TRUE"} -> the game's real playing_ticks (what a bot knows if told / carried
    over from an earlier round with the same settings)."""
    if isinstance(spec, str) or not spec.get("params"):
        return spec
    params = {k: (settings[k if k in settings else "playing_ticks"] if v == TRUE_VALUE else v)
              for k, v in spec["params"].items()}
    return {**spec, "params": params}


def play_pair(g: int, field: str, cand: dict, base: dict, override: dict | None = None,
              regime: str = "cap", shape: str = "final") -> dict:
    OVERRIDE.clear()
    OVERRIDE.update(override or {})
    others = field_of(field, shape)
    n = len(others) + N_SUBJECT
    rng = random.Random(7919 * g + FIELD_SEED[field])  # deterministic (no str hash)
    seats = list(range(n))
    rng.shuffle(seats)
    subject_seats = sorted(seats[:N_SUBJECT])
    m, st = _map(g, n, shape), _settings(g)
    if shape != "legacy":
        st["n_teams"] = n  # legacy keeps its session-1 settings dicts exactly
    out = {"game": g, "field": field, "split": "search" if g % 10 < 7 else "heldout"}
    for tag, spec in (("base", base), ("cand", cand)):
        pols, it = [], iter(others)
        for i in range(n):
            pols.append(regime_spec(resolve_true(spec, st) if i in subject_seats else next(it), regime))
        r = engine.run_one({"map": m, "settings": st, "policies": pols, "seed": g})
        out[tag] = sum(r["scores"][i] for i in subject_seats) / N_SUBJECT
        out[tag + "_zero"] = sum(r["stores_won"][i] == 0 for i in subject_seats)
    return out


def run(cand: dict, base: dict, games: int, fields: list[str], workers: int, start: int = 0,
        override: dict | None = None, regime: str = "cap", shape: str = "final") -> list[dict]:
    jobs = [(g, f) for f in fields for g in range(start, start + games)]
    with ProcessPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(play_pair, [j[0] for j in jobs], [j[1] for j in jobs], [cand] * len(jobs),
                           [base] * len(jobs), [override] * len(jobs), [regime] * len(jobs),
                           [shape] * len(jobs), chunksize=8))


def metrics(rows: list[dict]) -> dict:
    ratios = sorted(r["cand"] / r["base"] for r in rows if r["base"] > 0)
    if not ratios:
        return {}
    n = len(ratios)
    return {"n": n, "median_ratio": statistics.median(ratios), "mean_ratio": sum(ratios) / n,
            "p10_ratio": ratios[n // 10], "worst_ratio": ratios[0],
            "cand_mean": sum(r["cand"] for r in rows) / len(rows), "base_mean": sum(r["base"] for r in rows) / len(rows),
            "extra_zero_store": sum(r["cand_zero"] for r in rows) - sum(r["base_zero"] for r in rows)}


def accept(m: dict) -> bool:
    """WORKFLOW_DECISIONS 5.4 (applied per scenario on held-out games)."""
    return (m["median_ratio"] >= 1.02 and m["p10_ratio"] >= 0.97 and m["worst_ratio"] >= 0.90
            and m["extra_zero_store"] <= 0)


def report(rows: list[dict]) -> dict:
    out = {}
    for f in dict.fromkeys(r["field"] for r in rows):
        for split in ("search", "heldout"):
            sel = [r for r in rows if r["field"] == f and r["split"] == split]
            if sel:
                out[f"{f}/{split}"] = metrics(sel)
    return out


def spec(name: str, params: str | None) -> dict:
    return {"name": name, "params": json.loads(params)} if params else {"name": name}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cand", required=True)
    ap.add_argument("--params", default=None)
    ap.add_argument("--base", default="baseline")
    ap.add_argument("--base-params", default=None)
    ap.add_argument("--games", type=int, default=400)
    ap.add_argument("--fields", default="zoo,self")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--override", default=None, help='hidden settings JSON, e.g. {"rating_delta_scale": 0.25}')
    ap.add_argument("--regime", default="cap", choices=["cap", "sniper", "mixed"])
    ap.add_argument("--shape", default="final", choices=SHAPES,
                    help="final = 20 teams on 40-store maps (rules R1-R3); legacy = session-1 8-team fields")
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()
    cand, base = spec(a.cand, a.params), spec(a.base, a.base_params)
    rows = run(cand, base, a.games, a.fields.split(","), a.workers,
               override=json.loads(a.override) if a.override else None, regime=a.regime, shape=a.shape)
    rep = report(rows)
    for k, m in rep.items():
        print(f"{k:14s} n={m['n']:4d} median {m['median_ratio']:.3f} mean {m['mean_ratio']:.3f} "
              f"p10 {m['p10_ratio']:.3f} worst {m['worst_ratio']:.3f} extra-zero {m['extra_zero_store']:+d}"
              f"  {'ACCEPT' if accept(m) else ''}")
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "compare.json").write_text(json.dumps({"cand": cand, "base": base, "shape": a.shape,
                                                         "regime": a.regime, "report": rep}, indent=1))
        with open(a.out / "compare_games.csv", "w") as f:
            f.write(",".join(rows[0]) + "\n")
            for r in rows:
                f.write(",".join(str(r[k]) for k in rows[0]) + "\n")


if __name__ == "__main__":
    main()
