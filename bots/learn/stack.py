"""M6 — stacking: which valuation signal predicts what a store is really worth to us?

Games with two `valuation_probe` seats (play the tuned A1, record the raw A1 / A2 / A3 values of every
store they bid on) in a random field. For every store a probe team then OWNED, the target is the
realized profit per tick. Compared on held-out games (split by game seed):
  single signals (each calibrated by a 1-D linear fit on the training split): A1, A2 mean, A2 q30, A3
  meta-model (LightGBM) on all signals, and on all signals + the auction-time context features.

    uv run python -m learn.stack --games 1200 --out ../docs/results/M6
"""

from __future__ import annotations

import argparse
import json
import os
import random
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.metrics import r2_score

from learn.datagen import POOL, TUNED, store_features
from learn.surrogate import F_STORE
from sim import engine

SIGNALS = ["a1_ppt", "a2_gain_mean", "a2_gain_q", "a3_profit_per_tick", "a3_price_q50", "a3_price_q90"]


def one_game(g: int, tmp: str) -> list[dict]:
    rng = random.Random(15485863 * g + 3)
    n = rng.choice([6, 8, 10])
    st = engine.eval_kernel({"op": "sample_settings", "seed": 50000 + g})
    settings = {k: st[k] for k in ("playing_ticks", "max_stores_per_team", "demand_per_customer", "elasticity_k",
                                   "cancel_penalty_pct", "initial_rating")}
    settings["auction"] = "ZONE_PARALLEL" if st["zone_parallel"] else "SEQUENTIAL"
    m = engine.eval_kernel({"op": "default_map"}) if g % 5 == 0 else engine.eval_kernel(
        {"op": "generate_map", "seed": 50000 + g, "players": n, "stores_per_player": 2})
    lineup = [rng.choice(POOL) for _ in range(n)]
    probes = rng.sample(range(n), 2)
    paths = {}
    for i in probes:
        paths[i] = os.path.join(tmp, f"g{g}_t{i}.jsonl")
        lineup[i] = {"name": "record", "params": {"inner": "valuation_probe", "path": paths[i],
                                                  "inner_params": {"inner": "auction_a1", "inner_params": TUNED}}}
    r = engine.run_one({"map": m, "settings": settings, "policies": lineup, "seed": g})
    feats = {f["store_index"]: f for f in store_features(m, settings, n)}
    order = {a["store_index"]: a["order"] for a in r["auction"]}
    winner = {a["store_index"]: a["winner"] for a in r["auction"]}
    rows = []
    for i, path in paths.items():
        ex = None
        for line in open(path):
            d = json.loads(line)
            if d["type"] == "tick":
                ex = d["explain"]
                break
        os.remove(path)
        if not ex:
            continue
        vals: dict[int, dict] = {}
        for k, v in ex.items():
            if k.startswith("probe_"):
                _, si, name = k.split("_", 2)
                vals.setdefault(int(si), {})[name] = v
        for si, v in vals.items():
            if winner.get(si) != i:
                continue
            T = v.get("a1_plan_T", 50)
            rows.append({**feats[si], "game": g, "map_seed": g,
                         "order_frac": order[si] / max(1, len(r["auction"]) - 1),
                         "a1_ppt": v.get("a1_a1_value", 0) / max(1, T - 2),
                         "a2_gain_mean": v.get("a2_gain_mean", 0), "a2_gain_q": v.get("a2_gain_q", 0),
                         "a3_profit_per_tick": v.get("a3_profit_per_tick", 0),
                         "a3_price_q50": v.get("a3_price_q50", 0), "a3_price_q90": v.get("a3_price_q90", 0),
                         "target_ppt": r["store_profit"][si] / settings["playing_ticks"]})
    return rows


def analyse(df: pd.DataFrame) -> dict:
    test = df["map_seed"] % 10 >= 7
    tr, te = df[~test], df[test]
    y_tr, y_te = tr["target_ppt"], te["target_ppt"]
    out = {"rows": int(len(df)), "test_rows": int(test.sum()), "single": {}, "meta": {}}
    for s in ["a1_ppt", "a2_gain_mean", "a2_gain_q", "a3_profit_per_tick"]:
        lr = LinearRegression().fit(tr[[s]], y_tr)
        out["single"][s] = {"r2": float(r2_score(y_te, lr.predict(te[[s]]))),
                            "spearman": float(te[s].corr(y_te, method="spearman"))}
    for name, cols in (("signals", SIGNALS), ("signals + context", SIGNALS + F_STORE), ("context only", F_STORE)):
        m = lgb.LGBMRegressor(n_estimators=300, learning_rate=0.05, num_leaves=15, min_child_samples=30,
                              subsample=0.8, subsample_freq=1, colsample_bytree=0.8, verbose=-1).fit(tr[cols], y_tr)
        p = m.predict(te[cols])
        imp = dict(sorted(zip(cols, map(int, m.booster_.feature_importance("gain"))), key=lambda kv: -kv[1]))
        out["meta"][name] = {"r2": float(r2_score(y_te, p)), "spearman": float(pd.Series(p).corr(y_te.reset_index(drop=True), method="spearman")),
                             "top": dict(list(imp.items())[:6])}
    # where does each signal win? R2 by scarcity tercile and map type
    out["by_group"] = {}
    te = te.assign(scar=pd.cut(te["scarcity"], [0, 0.5, 0.9, 100], labels=["<0.5", "0.5-0.9", ">=0.9"]),
                   default_map=(te["map_seed"] % 5 == 0))
    for gname, gcol in (("scarcity", "scar"), ("default_map", "default_map")):
        for gv, sub in te.groupby(gcol, observed=True):
            key = f"{gname}={gv}"
            out["by_group"][key] = {"n": int(len(sub))}
            for s in ["a1_ppt", "a2_gain_mean", "a3_profit_per_tick"]:
                out["by_group"][key][s] = float(sub[s].corr(sub["target_ppt"], method="spearman"))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=1200)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--data", type=Path, default=Path("../data/m6"))
    ap.add_argument("--out", type=Path, default=Path("../docs/results/M6"))
    ap.add_argument("--analyse-only", action="store_true")
    a = ap.parse_args()
    a.data.mkdir(parents=True, exist_ok=True)
    if a.analyse_only:
        res = analyse(pd.read_parquet(a.data / "probe.parquet"))
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "stack.json").write_text(json.dumps(res, indent=1))
        print(json.dumps(res, indent=1))
        return
    rows = []
    with tempfile.TemporaryDirectory() as tmp, ProcessPoolExecutor(max_workers=a.workers) as ex:
        for r in ex.map(one_game, range(a.games), [tmp] * a.games, chunksize=4):
            rows.extend(r)
    df = pd.DataFrame(rows)
    df.to_parquet(a.data / "probe.parquet")
    res = analyse(df)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "stack.json").write_text(json.dumps(res, indent=1))
    print(json.dumps({k: res[k] for k in ("rows", "single", "meta")}, indent=1))


if __name__ == "__main__":
    main()
