"""MATEI item 3 (2026-12-05): why does the long-game discount lose on the default 8-team field?

Same-seat paired design (as the dashboard's /api/compare): seat 0 plays A, A_disc or A_plus2; the 7 / 19 rival
seats, the seed, the map and the settings are identical across the three variants -> per-game ratio
variant/A in seat 0. Fields:
  D8-X     default 24-store map, 8 teams, X's /api/compare rivals (4 research baselines + 3 zoo), default settings
  D8-zoo   default map, 8 teams, 7 zoo bots (rotating)
  D8-A     default map, 8 teams, 7 copies of champion A
  G20-mix  generated 40-store map (20 players x 2 stores), 20 teams: 4 research + 2 x 6 zoo + 3 x A
  G20-zoo  generated 40-store map, 20 teams, zoo rotating
  G20-A    generated 40-store map, 20 teams, 19 x A
each with the server-default settings (as /api/compare) and with Monte Carlo settings (`sample_settings`).
Playing ticks 500 in both. Per store we also keep our profit with A vs the variant (same auction -> the
delta is the pricing effect) and the store's competition (rival stores sharing at least one zone).

    uv run python -m learn.discount_fields --games 300 --out ../docs/results/discount-fields
"""

from __future__ import annotations

import argparse
import json
import os
import random
import statistics
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from learn.gates import bootstrap_median_ci
from sim import engine

ROOT = Path(__file__).resolve().parents[2]
ZOO = ["zoo_aggressive", "zoo_passive", "zoo_undercut", "zoo_premium", "zoo_go", "zoo_random"]
DIFFS = {"A_disc": {"price_discount_long": 5, "long_game_ticks": 250},
         "A_plus2": {"price_discount_long": 5, "long_game_ticks": 250, "max_supplier_premium": 6}}
FIELDS = ["D8-X", "D8-zoo", "D8-A", "G20-mix", "G20-zoo", "G20-A"]
EXTRA: dict[str, dict] = {}  # extra candidate variants (param diffs on top of A), e.g. guards


def champion() -> dict:
    return json.loads((ROOT / "workflow" / "champion.json").read_text(encoding="utf-8"))


def research() -> list[dict]:
    opp = json.loads((ROOT / "workflow" / "opponents.json").read_text(encoding="utf-8"))
    return [{"name": "baseline", "params": r["params"]} for r in opp.get("research", [])]


def rivals(field: str, g: int, A: dict) -> list[dict]:
    rng = random.Random(7919 * g + FIELDS.index(field))
    if field == "D8-X":
        return research() + [{"name": z} for z in ZOO[:3]]
    if field == "D8-zoo":
        return [{"name": ZOO[(g + k) % 6]} for k in range(7)]
    if field == "D8-A":
        return [A] * 7
    if field == "G20-mix":
        out = research() + [{"name": z} for z in ZOO for _ in range(2)] + [A] * 3
        rng.shuffle(out)
        return out
    if field == "G20-zoo":
        return [{"name": ZOO[(g + k) % 6]} for k in range(19)]
    if field == "G20-A":
        return [A] * 19
    raise ValueError(field)


def competition(m: dict) -> list[int]:
    """Per store: number of OTHER stores sharing at least one zone with it."""
    zs = [set(s["zones"]) for s in m["stores"]]
    return [sum(1 for j, z in enumerate(zs) if j != i and z & zi) for i, zi in enumerate(zs)]


def one(args) -> dict:
    field, sampled, g, variants, seed_base = args
    A = {"name": "auction_a1", "params": champion()["params"]}
    n = 8 if field.startswith("D8") else 20
    seed = seed_base + 1000 * g + 17 * FIELDS.index(field) + (7 if sampled else 0)
    m = (engine.eval_kernel({"op": "default_map"}) if n == 8 else
         engine.eval_kernel({"op": "generate_map", "seed": seed, "players": 20, "stores_per_player": 2}))
    if sampled:
        st = engine.eval_kernel({"op": "sample_settings", "seed": seed})
        settings = {k: st[k] for k in ("demand_per_customer", "elasticity_k", "cancel_penalty_pct", "initial_rating")}
    else:
        settings = {}
    settings.update(playing_ticks=500, n_teams=n, max_stores_per_team=2, auction="SEQUENTIAL")
    riv = rivals(field, g, A)
    comp = competition(m)
    out = {"field": field, "sampled": sampled, "game": g, "seed": seed, "n_stores": len(m["stores"]), "v": {}}
    for label, diff in variants.items():
        pol = {"name": "auction_a1", "params": {**A["params"], **diff}}
        r = engine.run_one({"map": m, "settings": settings, "policies": [pol] + riv, "seed": seed})
        mine = [a["store_index"] for a in r["auction"] if a["winner"] == 0]
        out["v"][label] = {"score": r["scores"][0], "stores": mine,
                           "store_profit": {i: r["store_profit"][i] for i in mine},
                           "comp": {i: comp[i] for i in mine},
                           "rival_scores": r["scores"][1:]}
    return out


def summarise(rows: list[dict], labels: list[str]) -> dict:
    res = {}
    for field in FIELDS:
        for sampled in (False, True):
            sub = [r for r in rows if r["field"] == field and r["sampled"] == sampled]
            if not sub:
                continue
            cell = {"n": len(sub)}
            for lab in labels:
                if lab == "A":
                    continue
                rs = [r["v"][lab]["score"] / r["v"]["A"]["score"] for r in sub if r["v"]["A"]["score"] > 0]
                lo, hi = bootstrap_median_ci(rs)
                cell[lab] = {"median": statistics.median(rs), "mean": statistics.mean(rs), "ci": [lo, hi],
                             "win": sum(x > 1 for x in rs) / len(rs),
                             "same_auction": sum(r["v"][lab]["stores"] == r["v"]["A"]["stores"] for r in sub) / len(sub),
                             "zero": sum(not r["v"][lab]["stores"] for r in sub)}
            cell["zero_A"] = sum(not r["v"]["A"]["stores"] for r in sub)
            res[f"{field}/{'mc' if sampled else 'default'}"] = cell
    return res


def gates(rows: list[dict], labels: list[str]) -> dict:
    """learn.gates per field (default + MC settings pooled): candidate vs A, same seat, same games."""
    from learn.gates import gate
    out = {}
    for field in FIELDS:
        sub = [r for r in rows if r["field"] == field]
        if not sub:
            continue
        for lab in labels:
            if lab == "A":
                continue
            gr = [{"game": i, "label": l, "score": r["v"][l]["score"], "stores_won": len(r["v"][l]["stores"])}
                  for i, r in enumerate(sub) for l in ("A", lab)]
            g = gate(gr, lab, "A")
            out[f"{field}/{lab}"] = {"n": g.games, "median": g.median_ratio, "ci": [g.ci_low, g.ci_high], "pass": g.accept,
                                     "no_harm": g.ci_high >= 1.0, "p10": [g.p10_cand, g.p10_ref], "zero": [g.zero_cand, g.zero_ref],
                                     "reasons": g.reasons}
    return out


def by_competition(rows: list[dict], lab: str = "A_disc") -> dict:
    """Same-auction games only: per-store profit delta (variant - A) by the store's competition level."""
    buckets: dict[str, list[float]] = {}
    for r in rows:
        a, v = r["v"]["A"], r["v"][lab]
        if a["stores"] != v["stores"]:
            continue
        for i in a["stores"]:
            c = a["comp"][i]
            key = f"{r['field'][:3]} comp={'0' if c == 0 else '1-2' if c <= 2 else '3-5' if c <= 5 else '6+'}"
            buckets.setdefault(key, []).append(v["store_profit"][i] - a["store_profit"][i])
    return {k: {"n": len(x), "mean_delta": statistics.mean(x), "median_delta": statistics.median(x),
                "share_pos": sum(d > 0 for d in x) / len(x)} for k, x in sorted(buckets.items())}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=300)
    ap.add_argument("--fields", nargs="*", default=FIELDS)
    ap.add_argument("--extra", default="{}", help='JSON {label: param diff on top of A}, e.g. a guarded discount')
    ap.add_argument("--seed0", type=int, default=31_000_001, help="seed block (use a fresh one to confirm)")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--out", type=Path, default=Path("../docs/results/discount-fields"))
    a = ap.parse_args()
    variants = {"A": {}, **DIFFS, **json.loads(a.extra)}
    jobs = [(f, s, g, variants, a.seed0) for f in a.fields for s in (False, True) for g in range(a.games)]
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        rows = list(ex.map(one, jobs, chunksize=4))
    a.out.mkdir(parents=True, exist_ok=True)
    res = {"games_per_cell": a.games, "variants": variants, "cells": summarise(rows, list(variants)),
           "gates": gates(rows, list(variants)),
           "by_competition": {lab: by_competition(rows, lab) for lab in variants if lab != "A"}}
    (a.out / "summary.json").write_text(json.dumps(res, indent=1))
    with open(a.out / "rows.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    for k, c in res["cells"].items():
        print(k, " ".join(f"{lab} {c[lab]['median']:.3f} [{c[lab]['ci'][0]:.3f},{c[lab]['ci'][1]:.3f}] "
                          f"same-auc {c[lab]['same_auction']:.0%}" for lab in variants if lab != "A"))
    print(json.dumps(res["by_competition"], indent=1))


if __name__ == "__main__":
    main()
