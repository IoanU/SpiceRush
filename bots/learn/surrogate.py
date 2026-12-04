"""M4 surrogates: LightGBM (default) + XGBoost (cross-check), split BY MAP SEED (never by row).

Tasks (features = what a bot can observe at decision time; hidden settings never used):
  profit  realized store profit of a sold store, from auction-time features      (store value)
  price   clearing price quantiles q10/q50/q90 -> P(win | bid) = P(price < bid)    (auction)
  sales   next-tick units sold from customers, price, stock, rating, avg_w         (pricing)
Also an "oracle" profit model that may see the hidden settings (upper bound on what learning the
settings online could add).

    uv run python -m learn.surrogate --data ../data/m4 --out ../docs/results/M4
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import mean_absolute_error, r2_score

F_STORE = ["shelf", "n_zones", "zone_pop_sum", "zone_pop_max", "members_mean", "members_max", "pop_per_store",
           "shelf_over_share", "n_stores", "n_zone_stores", "n_zones_map", "total_pop", "n_teams",
           "max_stores_per_team", "scarcity", "avg_w", "min_w", "supply_per_pop", "zone_parallel", "order_frac"]
F_HIDDEN = ["h_ticks", "h_dpc", "h_k", "h_penalty"]
F_SALES = ["customers", "price", "stock_before", "rating_before", "avg_w", "n_zones"]


def split(df: pd.DataFrame):
    test = df["map_seed"] % 10 >= 7
    return df[~test], df[test]


def lgb_fit(X, y, objective="regression", alpha=None, n=600):
    params = dict(objective=objective, n_estimators=n, learning_rate=0.05, num_leaves=63, min_child_samples=40,
                  subsample=0.8, subsample_freq=1, colsample_bytree=0.8, verbose=-1)
    if alpha is not None:
        params["alpha"] = alpha
    return lgb.LGBMRegressor(**params).fit(X, y)


def xgb_fit(X, y):
    return xgb.XGBRegressor(n_estimators=600, learning_rate=0.05, max_depth=8, subsample=0.8, colsample_bytree=0.8,
                            tree_method="hist").fit(X, y)


def reg_metrics(y, p) -> dict:
    return {"mae": float(mean_absolute_error(y, p)), "r2": float(r2_score(y, p)), "n": int(len(y))}


def calibration(y, p, bins=10) -> list[dict]:
    q = pd.qcut(p, bins, labels=False, duplicates="drop")
    d = pd.DataFrame({"y": y, "p": p, "q": q}).groupby("q").mean()
    return [{"pred": float(r.p), "actual": float(r.y)} for r in d.itertuples()]


def run(data: Path, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    models = data / "models"
    models.mkdir(exist_ok=True)
    res: dict = {}
    st = pd.read_parquet(data / "stores.parquet")
    sold = st[st["sold"] == 1]
    tr, te = split(sold)
    # ---- profit
    for name, feats in (("profit", F_STORE), ("profit_oracle", F_STORE + F_HIDDEN)):
        t0 = time.time()
        m = lgb_fit(tr[feats], tr["profit"])
        p = m.predict(te[feats])
        res[name] = {"lightgbm": reg_metrics(te["profit"], p), "train_s": time.time() - t0,
                     "calibration": calibration(te["profit"].values, p),
                     "importance": dict(sorted(zip(feats, map(int, m.booster_.feature_importance("gain"))),
                                               key=lambda kv: -kv[1]))}
        if name == "profit":
            mx = xgb_fit(tr[feats], tr["profit"])
            res[name]["xgboost"] = reg_metrics(te["profit"], mx.predict(te[feats]))
            res[name]["agreement_r2"] = float(r2_score(p, mx.predict(te[feats])))
            m.booster_.save_model(str(models / "profit.txt"))
    # ---- A3 target: profit PER TICK for stores owned by our strong policies (x the bot's planned T)
    strong = sold[sold["winner_policy"].isin(["baseline", "auction_a1", "auction_a1_tuned"])]
    s_tr, s_te = split(strong)
    m = lgb_fit(s_tr[F_STORE], s_tr["profit"] / s_tr["h_ticks"])
    p = m.predict(s_te[F_STORE])
    res["profit_per_tick"] = {"lightgbm": reg_metrics(s_te["profit"] / s_te["h_ticks"], p),
                              "calibration": calibration((s_te["profit"] / s_te["h_ticks"]).values, p)}
    m.booster_.save_model(str(models / "profit_per_tick.txt"))
    res["profit_decomposition_strong_owners_r2"] = {}
    for lab, f in (("observable", F_STORE), ("observable + game length", F_STORE + ["h_ticks"]),
                   ("all hidden settings (oracle)", F_STORE + F_HIDDEN)):
        mm = lgb_fit(s_tr[f], s_tr["profit"])
        res["profit_decomposition_strong_owners_r2"][lab] = float(r2_score(s_te["profit"], mm.predict(s_te[f])))
    # ---- clearing price quantiles -> P(win | bid)
    res["price"] = {"quantiles": {}}
    for a in (0.1, 0.5, 0.9):
        m = lgb_fit(tr[F_STORE], tr["price"], objective="quantile", alpha=a, n=400)
        p = m.predict(te[F_STORE])
        res["price"]["quantiles"][str(a)] = {"coverage": float((te["price"] <= p).mean()),
                                             "mae": float(mean_absolute_error(te["price"], p))}
        m.booster_.save_model(str(models / f"price_q{int(a * 100)}.txt"))
    res["price"]["xgboost_median_mae"] = float(mean_absolute_error(te["price"], xgb_fit(tr[F_STORE], tr["price"]).predict(te[F_STORE])))
    # ---- next-tick sales
    tk = pd.read_parquet(data / "ticks.parquet")
    ttr, tte = split(tk)
    m = lgb_fit(ttr[F_SALES], ttr["sold"])
    p = m.predict(tte[F_SALES])
    res["sales"] = {"lightgbm": reg_metrics(tte["sold"], p),
                    "xgboost": reg_metrics(tte["sold"], xgb_fit(ttr[F_SALES], ttr["sold"]).predict(tte[F_SALES])),
                    "importance": dict(sorted(zip(F_SALES, map(int, m.booster_.feature_importance("gain"))),
                                              key=lambda kv: -kv[1]))}
    # exact formula with the TRUE hidden dpc/k (oracle): min(stock, sum_z round(round(c*dpc)*(1-p/(k w))))
    frac = np.clip(1 - tte["price"] / (tte["h_k"] * tte["avg_w"]), 0, None)
    exact = np.minimum(tte["stock_before"], np.floor(np.floor(tte["customers"] * tte["h_dpc"] + 0.5) * frac + 0.5))
    res["sales"]["exact_formula_oracle"] = reg_metrics(tte["sold"], exact)
    m.booster_.save_model(str(models / "sales.txt"))
    res["data"] = {"store_rows": int(len(st)), "sold_rows": int(len(sold)), "tick_rows": int(len(tk)),
                   "games": int(st["game"].nunique()), "split": "map_seed % 10 >= 7 held out"}
    (out / "surrogates.json").write_text(json.dumps(res, indent=1))
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path("../data/m4"))
    ap.add_argument("--out", type=Path, default=Path("../docs/results/M4"))
    a = ap.parse_args()
    r = run(a.data, a.out)
    for k in ("profit", "profit_oracle", "sales"):
        print(k, {m: r[k][m] for m in r[k] if m in ("lightgbm", "xgboost", "exact_formula_oracle", "agreement_r2")})
    print("price quantile coverage", {q: round(v["coverage"], 3) for q, v in r["price"]["quantiles"].items()})
    print("top profit features", list(r["profit"]["importance"])[:6])


if __name__ == "__main__":
    main()
