"""M8 — neural-network arm, benchmarked against LightGBM first (PLAN §3, WORKFLOW_DECISIONS §9).

Task: forecast a store's units sold at the next shopping from its last W ticks of history
(customers, price, stock, rating, units sold) plus the next tick's known inputs (customers — exact
from the public ratings — price, stock). History is where sequence models could earn their keep: it
implicitly carries the hidden demand-per-customer and elasticity. Data: M4 traced engine games
(data/m4/ticks.parquet), split by map seed (held-out maps never seen in training).

Models: LightGBM (flattened window) | MLP | GRU | CfC (ncps, liquid time-constant) | LIF SNN
(snntorch, window as time steps) | ESN reservoir + ridge readout. Ceiling: the exact server formula
with the TRUE hidden dpc/k. Latency: one decision (batch 1) on CPU.

    uv run python -m nn.bench --out ../docs/results/M8
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import torch
from sklearn.metrics import mean_absolute_error, r2_score
from torch import nn

W = 8
HIST = ["customers", "price", "stock_before", "rating_before", "sold"]
NOW = ["customers", "price", "stock_before", "rating_before"]
torch.set_num_threads(8)


def windows(df: pd.DataFrame, max_rows: int, seed: int):
    """-> X_seq (n, W, 5) history, X_now (n, 4), y (n,), oracle (n,), map_seed (n,)."""
    df = df.sort_values(["game", "store_index", "tick"])
    seqs, nows, ys, orc, ms = [], [], [], [], []
    for (g, s), d in df.groupby(["game", "store_index"], sort=False):
        h = d[HIST].to_numpy(np.float64)
        now = d[NOW].to_numpy(np.float64)
        frac = np.clip(1 - d["price"].to_numpy() / (d["h_k"].to_numpy() * d["avg_w"].to_numpy()), 0, None)
        exact = np.minimum(d["stock_before"].to_numpy(), np.floor(np.floor(d["customers"].to_numpy() * d["h_dpc"].to_numpy() + 0.5) * frac + 0.5))
        for t in range(W, len(d)):
            seqs.append(h[t - W:t])
            nows.append(now[t])
            ys.append(h[t, 4])
            orc.append(exact[t])
            ms.append(g)
    X, N, y, o, m = map(np.asarray, (seqs, nows, ys, orc, ms))
    rng = np.random.default_rng(seed)
    idx = rng.permutation(len(y))[:max_rows]
    return X[idx], N[idx], y[idx], o[idx], m[idx]


class Scaler:
    def fit(self, X, N, y):
        self.mx, self.sx = X.reshape(-1, X.shape[-1]).mean(0), X.reshape(-1, X.shape[-1]).std(0) + 1e-6
        self.mn, self.sn = N.mean(0), N.std(0) + 1e-6
        self.my, self.sy = y.mean(), y.std() + 1e-6
        return self

    def __call__(self, X, N):
        return ((X - self.mx) / self.sx).astype(np.float32), ((N - self.mn) / self.sn).astype(np.float32)


class Head(nn.Module):
    def __init__(self, d_in, d_now=4, h=64):
        super().__init__()
        self.f = nn.Sequential(nn.Linear(d_in + d_now, h), nn.ReLU(), nn.Linear(h, 1))

    def forward(self, z, now):
        return self.f(torch.cat([z, now], -1)).squeeze(-1)


class MLP(nn.Module):
    def __init__(self):
        super().__init__()
        self.enc = nn.Sequential(nn.Flatten(), nn.Linear(W * 5, 64), nn.ReLU())
        self.head = Head(64)

    def forward(self, x, now):
        return self.head(self.enc(x), now)


class GRU(nn.Module):
    def __init__(self):
        super().__init__()
        self.rnn = nn.GRU(5, 32, batch_first=True)
        self.head = Head(32)

    def forward(self, x, now):
        return self.head(self.rnn(x)[0][:, -1], now)


class CfCNet(nn.Module):
    def __init__(self):
        super().__init__()
        from ncps.torch import CfC
        self.rnn = CfC(5, 32, batch_first=True)
        self.head = Head(32)

    def forward(self, x, now):
        return self.head(self.rnn(x)[0][:, -1], now)


class SNN(nn.Module):
    """Leaky integrate-and-fire layer driven by the window (one step per tick), membrane readout."""

    def __init__(self):
        super().__init__()
        import snntorch as snn
        from snntorch import surrogate
        self.fc = nn.Linear(5, 64)
        self.lif = snn.Leaky(beta=0.8, spike_grad=surrogate.fast_sigmoid())
        self.head = Head(64 + 64)

    def forward(self, x, now):
        mem = self.lif.init_leaky()
        spk_sum = 0
        for t in range(x.shape[1]):
            spk, mem = self.lif(self.fc(x[:, t]), mem)
            spk_sum = spk_sum + spk
        return self.head(torch.cat([mem, spk_sum / x.shape[1]], -1), now)


def train_torch(model, Xs, Ns, y, epochs=6, bs=1024, lr=2e-3, seed=0):
    torch.manual_seed(seed)
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    Xt, Nt, yt = torch.from_numpy(Xs), torch.from_numpy(Ns), torch.from_numpy(y.astype(np.float32))
    n = len(yt)
    for _ in range(epochs):
        perm = torch.randperm(n)
        for i in range(0, n, bs):
            b = perm[i:i + bs]
            loss = nn.functional.mse_loss(model(Xt[b], Nt[b]), yt[b])
            opt.zero_grad()
            loss.backward()
            opt.step()
    return model


def predict_torch(model, Xs, Ns):
    with torch.no_grad():
        return torch.cat([model(torch.from_numpy(Xs[i:i + 8192]), torch.from_numpy(Ns[i:i + 8192]))
                          for i in range(0, len(Xs), 8192)]).numpy()


def latency_torch(model, Xs, Ns, n=300):
    x, m = torch.from_numpy(Xs[:1]), torch.from_numpy(Ns[:1])
    with torch.no_grad():
        for _ in range(20):
            model(x, m)
        t0 = time.perf_counter()
        for _ in range(n):
            model(x, m)
    return (time.perf_counter() - t0) / n * 1e6


class ESN:
    def __init__(self, units=300, rho=0.9, seed=0, lam=1.0):
        rng = np.random.default_rng(seed)
        Wr = rng.normal(size=(units, units)) * (rng.random((units, units)) < 0.05)
        self.Wr = Wr * rho / np.max(np.abs(np.linalg.eigvals(Wr)))
        self.Win = rng.normal(scale=0.5, size=(5, units))
        self.lam = lam

    def states(self, Xs):
        h = np.zeros((len(Xs), self.Wr.shape[0]))
        for t in range(Xs.shape[1]):
            h = np.tanh(Xs[:, t] @ self.Win + h @ self.Wr)
        return h

    def fit(self, Xs, Ns, y):
        Z = np.hstack([self.states(Xs), Ns, np.ones((len(Ns), 1))])
        self.w = np.linalg.solve(Z.T @ Z + self.lam * np.eye(Z.shape[1]), Z.T @ y)
        return self

    def predict(self, Xs, Ns):
        return np.hstack([self.states(Xs), Ns, np.ones((len(Ns), 1))]) @ self.w


def metrics(y, p) -> dict:
    return {"mae": float(mean_absolute_error(y, p)), "r2": float(r2_score(y, p))}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path("../data/m4/ticks.parquet"))
    ap.add_argument("--rows", type=int, default=240000)
    ap.add_argument("--out", type=Path, default=Path("../docs/results/M8"))
    a = ap.parse_args()
    df = pd.read_parquet(a.data)
    X, N, y, oracle, ms = windows(df, a.rows, 0)
    test = ms % 10 >= 7
    sc = Scaler().fit(X[~test], N[~test], y[~test])
    Xs, Ns = sc(X, N)
    ytr = (y[~test] - sc.my) / sc.sy
    res = {"rows_train": int((~test).sum()), "rows_test": int(test.sum()), "window": W, "models": {}}
    res["models"]["exact formula (true hidden dpc, k) — ceiling"] = {**metrics(y[test], oracle[test]), "latency_us": None}
    # LightGBM on the flattened window + now
    flat = np.hstack([X.reshape(len(X), -1), N])
    t0 = time.time()
    g = lgb.LGBMRegressor(n_estimators=400, learning_rate=0.05, num_leaves=63, verbose=-1).fit(flat[~test], y[~test])
    pg = g.predict(flat[test])
    t1 = time.perf_counter()
    for i in range(300):
        g.predict(flat[test][i:i + 1])
    res["models"]["LightGBM (window)"] = {**metrics(y[test], pg), "train_s": time.time() - t0,
                                          "latency_us": (time.perf_counter() - t1) / 300 * 1e6,
                                          "latency_note": "Python sklearn API; the exported C++ trees run ~1 us (M5)"}
    print("LightGBM", res["models"]["LightGBM (window)"], flush=True)
    for name, ctor in (("MLP", MLP), ("GRU", GRU), ("CfC (liquid, ncps)", CfCNet), ("LIF SNN (snntorch)", SNN)):
        t0 = time.time()
        mdl = train_torch(ctor(), Xs[~test], Ns[~test], ytr)
        p = predict_torch(mdl, Xs[test], Ns[test]) * sc.sy + sc.my
        res["models"][name] = {**metrics(y[test], p), "train_s": time.time() - t0, "latency_us": latency_torch(mdl, Xs, Ns),
                               "params": int(sum(q.numel() for q in mdl.parameters()))}
        print(name, res["models"][name], flush=True)
    t0 = time.time()
    esn = ESN().fit(Xs[~test][:120000], Ns[~test][:120000], ytr[:120000])
    p = esn.predict(Xs[test], Ns[test]) * sc.sy + sc.my
    t1 = time.perf_counter()
    for i in range(300):
        esn.predict(Xs[i:i + 1], Ns[i:i + 1])
    res["models"]["ESN + ridge"] = {**metrics(y[test], p), "train_s": time.time() - t0,
                                    "latency_us": (time.perf_counter() - t1) / 300 * 1e6}
    print("ESN", res["models"]["ESN + ridge"], flush=True)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "nn_bench.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
