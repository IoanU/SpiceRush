"""Round 4c gates: statistics sized to the noise of a Sharpe ratio (Bailey & Lopez de Prado; Harvey & Liu).

r = daily out-of-sample returns, T = days, SR = mean / sd per day, g3 = skewness, g4 = kurtosis (normal = 3)
  excess Sharpe  Sharpe of r - 4% a year (equity / stable long tracks: the cash alternative is T-bills)
  PSR(c)         Phi((SR - c) sqrt(T - 1) / sqrt(1 - g3 SR + (g4 - 1) / 4 SR^2))   P(true Sharpe > c)
  MinTRL         (1 - g3 SR + (g4 - 1) / 4 SR^2) (1.645 / SR)^2 days                  days needed for PSR(0) = 95%
  DSR            PSR(SR0), SR0 = the best Sharpe N luckless trials would show:
                 sqrt(V / (T - 1)) ((1 - e) Phi^-1(1 - 1/N) + e Phi^-1(1 - 1/(N e))), e = 0.5772 (Euler)
  paired t       d = r_new - r_old on the same days; t = mean(d) / sd(d) sqrt(n)
  PBO (CSCV)     every half / half split of the windows: does the in-sample best trial rank below the median out of
                 sample? PBO = the share of splits where it does
"""
import itertools
import math

import numpy as np

RF = 0.04
KEEP_T = 1.0                                         # keep a change: paired t on the search days
MARGIN = {"long": 0.20, "day": 0.30}                 # adopt: check Sharpe must rise by this much (~0.25-0.3 x its SE)
TRAIN_MORE = 0.25                                    # triage: a gain this large earns another round
GATES_V2 = {"excess_sharpe_min": 0.75, "psr0_min": 0.95, "dsr_min": 0.90, "pbo_max": 0.30,
            "paper_band": (0.05, 0.95), "paper_match_min": 0.90, "max_drawdown_max": 0.20}
EXCESS_MARKETS = ("stable", "stocks", "stocks_x")
EULER = 0.5772156649


def _moments(r):
    from scipy.stats import kurtosis, skew
    r = np.asarray(r, float)
    sd = r.std()
    if len(r) < 3 or sd <= 0:
        return 0.0, 0.0, 3.0, 1.0
    s = r.mean() / sd
    g3, g4 = float(skew(r)), float(kurtosis(r, fisher=False))
    v = max(1 - g3 * s + (g4 - 1) / 4 * s * s, 1e-6)
    return float(s), g3, g4, v


def sharpe(r, ppy, rf=0.0):
    r = np.asarray(r, float) - rf / ppy
    sd = r.std()
    return float(r.mean() / sd * math.sqrt(ppy)) if len(r) > 1 and sd > 0 else 0.0


def psr(r, c=0.0):
    from scipy.stats import norm
    s, _, _, v = _moments(r)
    if s == 0:
        return 0.5 if c == 0 else 0.0
    return float(norm.cdf((s - c) * math.sqrt(len(r) - 1) / math.sqrt(v)))


def mintrl(r):
    s, _, _, v = _moments(r)
    return float(v * (1.645 / s) ** 2) if s > 0 else float("inf")


def dsr(r, n_trials):
    from scipy.stats import norm
    s, _, _, v = _moments(r)
    n = max(int(n_trials), 2)
    sr0 = math.sqrt(v / max(len(r) - 1, 1)) * ((1 - EULER) * norm.ppf(1 - 1 / n) + EULER * norm.ppf(1 - 1 / (n * math.e)))
    return psr(r, sr0)


def paired_t(new, old):
    d = np.asarray(new, float) - np.asarray(old, float)
    sd = d.std(ddof=1) if len(d) > 2 else 0.0
    return float(d.mean() / sd * math.sqrt(len(d))) if sd > 0 else 0.0


def paired_t_hac(new, old, lag=None):
    """paired_t with a Newey-West (Bartlett) long-run variance: daily return differences of overlapping strategies
    are autocorrelated (drift bands, monthly holdings), which the iid t above ignores. lag default: 4 (n/100)^(2/9)."""
    d = np.asarray(new, float) - np.asarray(old, float)
    d = d[np.isfinite(d)]
    n = len(d)
    if n < 3:
        return 0.0
    L = int(lag if lag is not None else math.floor(4 * (n / 100) ** (2 / 9)))
    e = d - d.mean()
    s = float(e @ e) / n
    for k in range(1, min(L, n - 1) + 1):
        s += 2 * (1 - k / (L + 1)) * float(e[k:] @ e[:-k]) / n
    return float(d.mean() / math.sqrt(s / n)) if s > 0 else 0.0


def pbo(perf):
    """perf: trials x windows (a score per window). CSCV over every half / half split of the windows."""
    M = np.asarray(perf, float)
    if M.ndim != 2 or M.shape[0] < 3 or M.shape[1] < 4:
        return None
    S = M.shape[1] - M.shape[1] % 2
    M = M[:, :S]
    below = n = 0
    for ins in itertools.combinations(range(S), S // 2):
        oos = [j for j in range(S) if j not in ins]
        best = int(np.argmax(M[:, list(ins)].mean(1)))
        o = M[:, oos].mean(1)
        rank = (o < o[best]).sum() / (len(o) - 1)             # 0 = worst, 1 = best out of sample
        below += rank < 0.5
        n += 1
    return float(below / n)


def band(r, days=20, n=2000, block=5, seed=0):
    """The 5-95% range of `days`-day returns, from blocks of `block` consecutive out-of-sample days."""
    r = np.asarray(r, float)
    if len(r) < 3 * block:
        return None
    rng = np.random.default_rng(seed)
    k = int(math.ceil(days / block))
    out = [float(np.prod(1 + r[(rng.integers(0, len(r) - block, k)[:, None] + np.arange(block)).ravel()][:days]) - 1)
           for _ in range(n)]
    return float(np.quantile(out, 0.05)), float(np.median(out)), float(np.quantile(out, 0.95))


def card(r, ppy, n_trials, market, perf=None):
    """Every gate for one track's out-of-sample daily returns."""
    rf = RF if market in EXCESS_MARKETS else 0.0
    eq = np.cumprod(1 + np.asarray(r, float))
    dd = float((1 - eq / np.maximum.accumulate(eq)).max()) if len(eq) else 0.0
    c = {"days": int(len(r)), "sharpe": sharpe(r, ppy), "excess_sharpe": sharpe(r, ppy, rf), "psr0": psr(r),
         "dsr": dsr(r, n_trials), "mintrl_days": mintrl(r), "trials": int(n_trials), "maxdd": dd,
         "pbo": pbo(perf) if perf is not None else None, "band_4w": band(r, 20 if ppy == 252 else 28)}
    g = GATES_V2
    c["pass"] = {"excess_sharpe": c["excess_sharpe"] >= g["excess_sharpe_min"], "psr0": c["psr0"] >= g["psr0_min"],
                 "dsr": c["dsr"] >= g["dsr_min"], "mintrl": c["mintrl_days"] <= len(r),
                 "pbo": None if c["pbo"] is None else c["pbo"] <= g["pbo_max"], "maxdd": dd <= g["max_drawdown_max"]}
    c["edge_gate"] = all(v for v in c["pass"].values() if v is not None)
    return c


ALPHA_T_MIN = 2.0                                    # real_money_gates_v3: the residual edge must be this significant


def residual_alpha(r, bench, ppy=252, lag=5):
    """The residual-edge-analyzer idea: r_t = alpha + beta * bench_t + e_t (OLS), Newey-West (HAC, `lag` days) t-stat
    of alpha. Returns alpha per year, its t, beta, R^2 and the share of the return explained by the benchmark. A bot
    whose return is mostly beta has no edge of its own, even with a good Sharpe."""
    r, b = np.asarray(r, float), np.asarray(bench, float)
    m = np.isfinite(r) & np.isfinite(b)
    r, b = r[m], b[m]
    n = len(r)
    if n < 60 or b.std() == 0:
        return None
    X = np.c_[np.ones(n), b]
    coef, *_ = np.linalg.lstsq(X, r, rcond=None)
    e = r - X @ coef
    XtX = np.linalg.inv(X.T @ X)
    S = (X * e[:, None]).T @ (X * e[:, None])
    for L in range(1, lag + 1):
        w = 1 - L / (lag + 1)
        G = (X[L:] * e[L:, None]).T @ (X[:-L] * e[:-L, None])
        S += w * (G + G.T)
    se = np.sqrt(np.diag(XtX @ S @ XtX))
    r2 = 1 - e.var() / r.var() if r.var() > 0 else 0.0
    tot = r.mean()
    return {"alpha_yr": float(coef[0] * ppy), "alpha_t": float(coef[0] / se[0]) if se[0] > 0 else 0.0,
            "beta": float(coef[1]), "r2": float(r2),
            "explained_by_bench": float(coef[1] * b.mean() / tot) if tot != 0 else None,
            "pass": bool(coef[0] > 0 and coef[0] / se[0] >= ALPHA_T_MIN) if se[0] > 0 else False}
