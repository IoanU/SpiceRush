"""Derive a store-value formula from the feature table (programmatic, no hand-picked coefficients).

Split by game seed (30 % held out). Metrics on held-out stores: R2 of the value, Spearman over all stores, and
the mean within-game Spearman (ranking the stores of one game is what the auction decision uses).
  1. references: the mechanics-based values th_prior / th_hidden / th_final (one scale fitted on train)
  2. upper bounds: gradient-boosted trees on A (auction-time), A+B (+ hidden), A+B+C (+ final competition)
  3. formula search: power law  value = exp(b0) x prod_i x_i^b_i  over a library of positive factors;
     LassoCV (5 folds, grouped by game) picks the factors, OLS refits the selected ones -> explicit formula.
     Two libraries: auction-time only (hidden settings at their priors), and with the hidden settings.
    python fit.py features.npz
"""
import sys

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import LassoCV, LinearRegression
from sklearn.model_selection import GroupKFold

z = np.load(sys.argv[1])
cols = list(z["columns"])
X = z["data"]
col = lambda n: X[:, cols.index(n)]
y = col("target")
seed = col("seed").astype(np.int64)
test = (seed * 2654435761 % 100) < 30
train = ~test
print(f"stores: {len(y)} (train {train.sum()}, held-out {test.sum()}), games {len(np.unique(seed))}")


def ranks(a):
    o = np.argsort(a, kind="stable")
    r = np.empty(len(a))
    r[o] = np.arange(len(a))
    return r


def spearman(a, b):
    return np.corrcoef(ranks(a), ranks(b))[0, 1] if len(a) > 2 else np.nan


def within_game(pred, mask):
    vals = []
    for g in np.unique(seed[mask]):
        m = mask & (seed == g)
        if m.sum() >= 4:
            vals.append(spearman(pred[m], y[m]))
    return np.nanmean(vals)


def report(name, pred):
    t = test
    ss = ((y[t] - pred[t]) ** 2).sum() / ((y[t] - y[t].mean()) ** 2).sum()
    print(f"  {name:46s} R2 {1 - ss:6.3f}  spearman {spearman(pred[t], y[t]):.3f}  within-game {within_game(pred, t):.3f}")


print("\n1. mechanics-based references (one scale fitted on train)")
for n in ("th_prior", "th_hidden", "th_final"):
    x = col(n)
    a = (x[train] @ y[train]) / (x[train] @ x[train])
    report(n, a * x)

print("\n2. gradient-boosted trees (upper bounds of what the features can explain)")
A = [c for c in cols if c.startswith("A_")]
B = [c for c in cols if c.startswith("B_")]
C = [c for c in cols if c.startswith("C_")]
for name, feats in (("trees on A (auction-time)", A + ["th_prior"]),
                    ("trees on A + B (hidden settings known)", A + B + ["th_prior", "th_hidden"]),
                    ("trees on A + B + C (+ final competition)", A + B + C + ["th_prior", "th_hidden", "th_final"])):
    F = np.column_stack([col(c) for c in feats])
    gb = HistGradientBoostingRegressor(max_iter=400, learning_rate=0.06, max_leaf_nodes=31, random_state=0)
    gb.fit(F[train], y[train])
    report(name, gb.predict(F))

print("\n3. power-law formula search (LassoCV picks the factors, OLS refits them)")
pos = y > 0
LIB_A = ["th_prior", "A_exp_cust", "A_eq_cust", "A_pop", "A_shelf", "A_zones", "A_avg_w", "A_minp", "A_cap_per_pop",
         "A_P", "A_q", "A_T", "A_members", "A_pop_share", "A_n_stores"]
LIB_AB = LIB_A + ["th_hidden", "B_dpc", "B_k", "B_init_rating", "B_pop_per_player", "B_sup_cap_mult", "B_shelf_factor",
                  "B_multi", "B_stores_per_zone"]
extra = {"1+order": 1 + col("A_order")}


def factor(n):
    return extra[n] if n in extra else col(n)


for name, lib in (("auction-time formula (hidden at priors)", LIB_A + ["1+order"]),
                  ("formula with hidden settings", LIB_AB + ["1+order"])):
    lib = [n for n in lib if np.all(factor(n)[pos] > 0)]
    L = np.column_stack([np.log(factor(n)) for n in lib])
    ly = np.log(np.where(pos, y, 1))
    tr = train & pos
    mu, sd = L[tr].mean(0), L[tr].std(0) + 1e-12
    Ls = (L[tr] - mu) / sd
    folds = list(GroupKFold(5).split(Ls, ly[tr], groups=seed[tr]))  # folds never split a game
    lasso = LassoCV(cv=folds, alphas=60, max_iter=20000)
    lasso.fit(Ls, ly[tr])
    keep = [i for i, b in enumerate(lasso.coef_) if abs(b) > 1e-3]
    ols = LinearRegression().fit(L[tr][:, keep], ly[tr])
    pred = np.exp(ols.intercept_ + L[:, keep] @ ols.coef_)
    # mean of a log-normal: correct the bias of exp(E[log y])
    resid = ly[tr] - (ols.intercept_ + L[tr][:, keep] @ ols.coef_)
    pred = pred * np.exp(resid.var() / 2)
    report(name, pred)
    terms = " x ".join(f"{lib[i]}^{ols.coef_[j]:.3f}" for j, i in enumerate(keep))
    print(f"     value = {np.exp(ols.intercept_):.4g} x {terms}")
    print(f"     ({len(keep)} of {len(lib)} factors kept, lasso alpha {lasso.alpha_:.4g})")
