"""Markets: candles -> features -> a model's view of the next H bars -> positions -> money, judged walk-forward.

Shared by _markets_sweeps (the shoot-out and the self-improvement loop), _markets_paper (paper trading)
and 01_markets_app (live app).

    Panel        one market (crypto: top-20 coins vs USDT; stocks: 10 US stocks / ETFs; btc2012: Bitcoin alone
                 from 2012, Kaggle / Bitstamp, with the 2013, 2014 and 2018 crashes) at one timeframe
                 (5m, 1h, 1d), aligned as arrays [asset, bar]; data frozen at END so every run is comparable
    features     everything known at the close of bar t: returns over 1 / 4 / 16 / 64 bars in units of the
                 asset's own volatility, volatility regime, bar range, volume surprise, taker-buy share,
                 futures funding, the market leader's move (BTC / SPY), hour and weekday
    targets      y_ret: the log return from the open of t+1 to the open of t+1+H, in volatility units
                 y_vol: log of the realised volatility over those H bars relative to the current estimate
    models       every model sees a window of the last T bars of every asset and predicts (y_ret, y_vol)
                   SNN        lif (recurrent LIF, surrogate gradients), lsm (spiking reservoir + ridge readout)
                   LNN        cfc (closed-form continuous-time liquid network, ncps)
                   ANN        gru, mlp, esn (tanh reservoir + ridge readout)
                   classical  ridge, gbm (gradient-boosted trees), momentum, meanrev, buyhold, random
                   checks     perfect (sees the future: must win hugely), shuffled (random targets: must not)
    strategy     at every H-th bar: rank the assets by predicted y_ret, keep the top_k above a threshold,
                 size them (equal / inverse predicted volatility / by signal), long or long-short
    risk         hard rules the self-improvement loop can never change (RISK): at most 50% in one asset, no
                 leverage, a 5% daily loss stop, and the kill switch: 20% below the peak -> everything sold, flat for
                 30 days (live: you review it), then a fresh start; success needs zero kills
    costs        fee + half spread + slippage per side on every change of position (COST); funding on
                 long-short (perpetual futures) positions
    judge        walk-forward: 4 validation folds (train on everything before each, with an embargo of H bars),
                 then a lockbox (the last 12 months before END) that the loop never sees

Execution has no look-ahead: a decision at the close of bar t is filled at the open of bar t+1 and earns
the open-to-open returns from there.
"""
import hashlib
import json
import math
import os
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as Fnn

import common as C
import models as M
from data import markets as MK

VERSION = 2
HERE = Path(__file__).resolve().parent
DEV = "cuda" if torch.cuda.is_available() else "cpu"
OUT = C.OUT / "models" / "markets"
TIMEFRAMES = ("5m", "1h", "1d")
ASSETS = {"crypto": MK.COINS, "stocks": MK.STOCKS, "btc2012": ("BTC",), "stable": MK.STABLE, "stocks_x": MK.STOCKS_X,
          "scalp": ("BTC", "ETH")}
REF = {"crypto": "BTC", "stocks": "SPY", "btc2012": "BTC", "stable": "SPY", "stocks_x": "SPY", "scalp": "BTC"}
EQUITY = ("stocks", "stable", "stocks_x")             # exchange-traded: market hours, no funding, stock fees
TIGHT = ("SPY", "QQQ", "GLD", "TLT", "IEF", "SHY", "BIL", "VT")   # ETFs with ~0.5 bp half spreads
END = os.environ.get("MARKETS_END", "2026-10-01")   # data frozen here: everything after is for paper trading
#                                                     (the Saturday re-learning moves it forward: MARKETS_END=YYYY-MM-DD)
START = {"5m": "2020-01-01", "1m": "2023-01-01"}                         # 5m bars before 2020 are left out (memory, thin altcoin trading)
LOCKBOX_DAYS = 365
COST = {"crypto": 0.0012, "stocks": 0.0003, "btc2012": 0.0012, "stable": 0.0003, "stocks_x": 0.0003, "scalp": 0.0012}         # per side: crypto 0.10% taker fee + 0.02% spread / slippage
RISK = dict(max_weight=0.5, max_gross=1.0, kill_dd=0.20, day_loss=0.05, cooldown_days=30)
SESSIONS = {"asia": (0, 8), "eu": (7, 16), "us": (13, 21), "overlap": (13, 16)}   # UTC hours, [start, end)
HORIZON = {"5m": 12, "1h": 4, "1d": 1, "1m": 15}
EMB = 2 + 2 * 12 * 4                                  # the embargo between training and a fold (bars); fixed so that
#                                                       adding a timeframe never moves the folds of the others               # default bars ahead (1 h, 4 h, 1 day)
REGIMES = {"covid": ("2020-02-15", "2020-05-15", "COVID crash, March 2020"),
           "luna": ("2022-04-20", "2022-07-20", "LUNA / Terra collapse, May 2022"),
           "ftx": ("2022-10-25", "2023-01-25", "FTX collapse, November 2022")}

FEATS = ["r1", "r4", "r16", "r64", "volr", "lvol", "range", "trend", "rsi", "vz", "taker", "fund", "ref1", "ref16",
         "hsin", "hcos", "dsin", "dcos"]
GROUPS = {"price": ["r1", "r4", "r16", "r64", "volr", "lvol", "range", "trend", "rsi"],
          "volume": ["r1", "r4", "r16", "r64", "volr", "lvol", "range", "trend", "rsi", "vz", "taker"],
          "all": FEATS, "all+news": FEATS}           # + the NEWS block of _news.py (round 3)

DEFAULT = dict(model="gru", T=48, H=None, feats="all", units=64, lr=3e-3, online=0, seed=0,
               target="abs", thr=0.0, top_k=3, sizing="equal", direction="long", surprise=0, vol_target=0,
               band=0.0, primary="none",
               # round 2 (research): regime gate, cost gate, fee tier, triple barrier, own-volatility scaling,
               # spike-encoded inputs (lif / lsm), ensemble members
               regime="none", cost_gate=0, fees="taker", stop_atr=0, target_atr=0, self_vol=0, encode="raw",
               members="",
               # round 3 (news): a burst of bad news drops the asset; trade smaller on FOMC / CPI / jobs days
               news_filter=0, calendar_gate=0,
               # round 4 (day trading): style (none / intraday / swing / scalp), max bars a position is held, hours
               style="none", max_hold=0, session="all",
               # round 4b (signal-group exits): single, ladder (TP1 1R 50% / TP2 2R 30% / trailing runner, stop to
               # breakeven after TP1) or moving (the stop climbs to the previous target, Cornix "moving target")
               exit_plan="single",
               # round 4c: networks trained with seeds seed .. seed+n-1, their predictions averaged (steadier)
               seeds=1)
FAMILY = {"lif": "SNN", "lsm": "SNN", "cfc": "LNN", "gru": "ANN", "mlp": "ANN", "esn": "ANN",
          "ridge": "classical", "gbm": "classical", "momentum": "classical", "meanrev": "classical",
          "trend": "classical", "rsi_pullback": "classical", "godmode": "classical", "godmode_x": "classical",
          "ctrend": "classical", "vmom": "classical", "overnight": "classical", "ens": "ANN", "pead": "classical",
          "buyhold": "classical", "random": "classical", "perfect": "check", "shuffled": "check"}
NN_KINDS, RES_KINDS, FIT_KINDS = ("lif", "cfc", "gru", "mlp"), ("lsm", "esn"), ("ridge", "gbm")
MODEL_KEYS = ("model", "T", "H", "feats", "units", "lr", "online", "seed", "target")
NEW_MODEL_KEYS = ("encode", "members", "seeds")     # enter the cache key only when not default (round-1 caches stay valid)


def _mkey(cfg):
    d = {k: cfg[k] for k in MODEL_KEYS}
    d.update({k: cfg[k] for k in NEW_MODEL_KEYS if cfg.get(k, DEFAULT[k]) != DEFAULT[k]})
    return d


def config(**kw):
    c = dict(DEFAULT)
    c.update({k: v for k, v in kw.items() if v is not None or k not in c})
    return c


def _hash(obj):
    return hashlib.md5(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()[:12]


# ---- panel ------------------------------------------------------------------------------------------
def _frame(market, asset, tf):
    if market == "scalp":                                       # Binance 1-minute candles (BTC, ETH)
        return MK.crypto(asset, tf, refresh=False)
    if market == "btc2012":                                     # Bitstamp BTC/USD from 2012 (Kaggle): 3 more crashes
        return MK.btc_kaggle(tf)
    if market == "crypto":
        return MK.crypto(asset, tf, refresh=False)
    if tf == "1d" or not MK.alpaca_ready():
        return MK.stocks(asset, tf)
    try:
        return MK.stocks_alpaca(asset, tf)
    except Exception as e:                                      # keys wrong or API down: Yahoo's shorter history
        print(f"  alpaca {asset} {tf}: {e}; using Yahoo")
        return MK.stocks(asset, tf)


def _session(df, tf):
    """Regular US trading hours only (09:30-16:00 New York) for intraday stock bars."""
    if tf == "1d":
        return df
    ny = df.index.tz_convert("America/New_York")
    m = (ny.hour * 60 + ny.minute >= 570) & (ny.hour * 60 + ny.minute < 960) & (ny.dayofweek < 5)
    return df[m]


def _features(df, market):
    """Per-asset features (DataFrame on the asset's own bars), all from the past and present only."""
    import pandas as pd
    r = np.log(df["close"]).diff()
    vol = r.ewm(span=48, min_periods=48).std().clip(lower=1e-5)
    f = pd.DataFrame(index=df.index)
    for k in (1, 4, 16, 64):
        f[f"r{k}"] = r.rolling(k).sum() / (vol * math.sqrt(k))
    f["volr"] = np.log(r.ewm(span=8, min_periods=8).std().clip(lower=1e-6) / vol)
    lv = np.log(vol)
    f["lvol"] = (lv - lv.rolling(960, min_periods=200).mean()) / lv.rolling(960, min_periods=200).std().clip(lower=1e-3)
    f["range"] = np.log(df["high"] / df["low"]) / vol - 1.5
    c = df["close"]
    f["trend"] = np.log(c.ewm(span=50, min_periods=50).mean() / c.ewm(span=200, min_periods=200).mean()) / (vol * math.sqrt(50))
    up, dn = r.clip(lower=0).ewm(alpha=1 / 14, min_periods=14).mean(), (-r.clip(upper=0)).ewm(alpha=1 / 14, min_periods=14).mean()
    f["rsi"] = (100 - 100 / (1 + up / dn.replace(0, np.nan)) - 50) / 20          # RSI(14): 0 -> -2.5, 50 -> 0, 100 -> +2.5
    lvo = np.log1p(df["volume"])
    f["vz"] = (lvo - lvo.rolling(96, min_periods=48).mean()) / lvo.rolling(96, min_periods=48).std().clip(lower=1e-3)
    f["taker"] = (df["taker_buy"] / df["volume"].replace(0, np.nan) - 0.5) * 10 if "taker_buy" in df else 0.0
    return f, r, vol


RULE = {"1m": "1min", "5m": "5min", "1h": "1h", "1d": "1D"}
CT_NAMES = ["ma3", "ma5", "ma10", "ma20", "ma50", "ma100", "ma200", "macd", "macd_sig", "stoch_k", "stoch_d", "cci",
            "rsi14", "rsi28", "vma3", "vma5", "vma10", "vma20"]


def _ctrend_feats(df, vol):
    """The CTREND indicators (Fieberg et al., JFQA): price vs moving averages over 3-200 bars, MACD, stochastic
    oscillator, CCI, RSI and volume vs its averages, each scaled to roughly unit size."""
    import pandas as pd
    c, h, l, v = df["close"], df["high"], df["low"], df["volume"]
    f = pd.DataFrame(index=df.index)
    for k in (3, 5, 10, 20, 50, 100, 200):
        f[f"ma{k}"] = np.log(c / c.rolling(k, min_periods=k).mean()) / (vol * math.sqrt(k))
    e12, e26 = c.ewm(span=12, min_periods=26).mean(), c.ewm(span=26, min_periods=26).mean()
    macd = (e12 - e26) / c
    f["macd"] = macd / vol
    f["macd_sig"] = (macd - macd.ewm(span=9, min_periods=9).mean()) / vol
    hh, ll = h.rolling(14, min_periods=14).max(), l.rolling(14, min_periods=14).min()
    k_ = (c - ll) / (hh - ll).replace(0, np.nan)
    f["stoch_k"], f["stoch_d"] = (k_ - 0.5) * 4, (k_.rolling(3).mean() - 0.5) * 4
    tp = (h + l + c) / 3
    sma = tp.rolling(20, min_periods=20).mean()
    md = (tp - sma).abs().rolling(20, min_periods=20).mean()          # mean deviation (approximation of CCI's)
    f["cci"] = (tp - sma) / (0.015 * md.replace(0, np.nan)) / 100
    r = np.log(c).diff()
    for n in (14, 28):
        up, dn = r.clip(lower=0).ewm(alpha=1 / n, min_periods=n).mean(), (-r.clip(upper=0)).ewm(alpha=1 / n, min_periods=n).mean()
        f[f"rsi{n}"] = (100 - 100 / (1 + up / dn.replace(0, np.nan)) - 50) / 20
    lv = np.log1p(v)
    base = lv.rolling(50, min_periods=50).mean()
    for k in (3, 5, 10, 20):
        f[f"vma{k}"] = lv.rolling(k, min_periods=k).mean() - base
    return f[CT_NAMES]


def arrays(frames, market, tf, funding=None):
    """Aligned arrays from per-asset candle DataFrames (the panel, or the live window of the paper trader).
    funding: {asset: funding-rate Series} (default: Binance's monthly files)."""
    import pandas as pd
    idx = pd.to_datetime(np.unique(np.concatenate([d.index.asi8 for d in frames.values()])), utc=True).as_unit("ns")
    names = list(frames)
    A, N = len(names), len(idx)
    X = np.zeros((A, N, len(FEATS)), np.float32)
    ok = np.zeros((A, N), bool)
    op, g, vol, rr, fund = (np.zeros((A, N), np.float32) for _ in range(5))
    fv = np.zeros((A, N), bool)                                  # features valid (ok also needs the next two opens)
    hi, lo, cl, atr = (np.zeros((A, N), np.float32) for _ in range(4))
    CT = np.zeros((A, N, len(CT_NAMES)), np.float32)
    ref = REF[market]
    feats = {}
    for i, a in enumerate(names):
        df = frames[a]
        f, r, v = _features(df, market)
        if market == "crypto":
            try:
                fr = (funding or {}).get(a)
                fr = MK.funding(a)["funding"] if fr is None else fr
                fr.index = fr.index.as_unit("ns")
                f["fund"] = fr.reindex(df.index, method="ffill").fillna(0).values * 1000
                bar_f = fr.groupby(fr.index.floor(RULE[tf])).sum().reindex(df.index).fillna(0)
                fund[i] = bar_f.reindex(idx).fillna(0).values
            except Exception:
                f["fund"] = 0.0
        else:
            f["fund"] = 0.0
        feats[a] = (f, r, v, df)
    rf = feats[ref][0] if ref in feats else None
    for i, a in enumerate(names):
        f, r, v, df = feats[a]
        if rf is not None:
            f["ref1"] = rf["r1"].reindex(df.index).values
            f["ref16"] = rf["r16"].reindex(df.index).values
        else:
            f["ref1"] = f["ref16"] = 0.0
        hrs = df.index.hour + df.index.minute / 60
        f["hsin"], f["hcos"] = np.sin(2 * np.pi * hrs / 24), np.cos(2 * np.pi * hrs / 24)
        f["dsin"], f["dcos"] = np.sin(2 * np.pi * df.index.dayofweek / 7), np.cos(2 * np.pi * df.index.dayofweek / 7)
        fa = f[FEATS].reindex(idx)
        valid = fa[["r1", "r64", "lvol", "vz", "trend"]].notna().all(1).values & df["close"].reindex(idx).notna().values
        X[i] = np.clip(fa.fillna(0).values, -5, 5)
        fv[i] = valid
        o = df["open"].reindex(idx)
        nxt = (o.shift(-2) / o.shift(-1) - 1)
        g[i] = np.nan_to_num(nxt.values, nan=0.0, posinf=0, neginf=0)
        valid &= nxt.notna().values
        ok[i] = valid
        op[i] = np.nan_to_num(o.ffill().values)
        vol[i] = np.nan_to_num(v.reindex(idx).values, nan=1.0)
        rr[i] = np.nan_to_num(r.reindex(idx).values)
        hi[i] = np.nan_to_num(df["high"].reindex(idx).ffill().values)
        lo[i] = np.nan_to_num(df["low"].reindex(idx).ffill().values)
        cl[i] = np.nan_to_num(df["close"].reindex(idx).ffill().values)
        tr = pd.concat([df["high"] - df["low"], (df["high"] - df["close"].shift()).abs(),
                        (df["low"] - df["close"].shift()).abs()], axis=1).max(1)
        atr[i] = np.nan_to_num((tr.ewm(alpha=1 / 14, min_periods=14).mean() / df["close"]).reindex(idx).values)
        CT[i] = np.clip(np.nan_to_num(_ctrend_feats(df, v).reindex(idx).values), -5, 5)
    return dict(hi=hi, lo=lo, cl=cl, atr=atr, CT=CT, X=X, ok=ok, op=op, g=g, vol=vol, r=rr, fund=fund, time_ns=idx.as_unit("ns").asi8,
                assets=np.array(names), feat_names=np.array(FEATS), fv=fv)


def _frames(market, tf):
    """The candles of every asset of a market, cut to [START, END)."""
    import pandas as pd
    frames = {}
    for a in ASSETS[market]:
        try:
            df = _frame(market, a, tf)
            df = _session(df, tf) if market in EQUITY else df
        except Exception as e:
            print(f"  {a}: {e}")
            continue
        df.index = df.index.as_unit("ns")
        df = df[(df.index >= pd.Timestamp(START.get(tf, "2000-01-01"), tz="UTC")) & (df.index < pd.Timestamp(END, tz="UTC"))]
        if len(df) > 500:
            frames[a] = df
    return frames


class Panel:
    """Arrays [asset, bar] of one market at one timeframe (cached in _out/models/markets).

    X (A, N, F) features (0 where missing), ok (A, N) tradable with valid features, op (A, N) open prices,
    g (A, N) the open-to-open return earned by a position decided at bar t (open t+1 -> open t+2),
    vol (A, N) per-bar volatility, r (A, N) log close returns, fund (A, N) funding paid by a long held over bar t."""

    def __init__(self, market, tf):
        self.market, self.tf = market, tf
        path = OUT / f"panel_{market}_{tf}_{END}_v{VERSION}.npz"
        if not path.exists():
            self._build(path)
        with np.load(path, allow_pickle=True) as z:
            for k in z.files:
                setattr(self, k, z[k])
        import pandas as pd
        self.time = pd.to_datetime(self.time_ns.astype("int64"), utc=True)
        self.assets = list(self.assets)
        self.A, self.N = self.ok.shape
        days = (self.time[-1] - self.time[0]).total_seconds() / 86400
        self.bpy = float(self.N / days * 365.25)                    # bars per year
        self.cost = COST[market]
        self.H = HORIZON[tf]

    def _build(self, path):
        print(f"building the {self.market} {self.tf} panel ...", flush=True)
        arr = arrays(_frames(self.market, self.tf), self.market, self.tf)
        arr = {k: v for k, v in arr.items() if k not in ("hi", "lo", "cl", "atr", "CT", "fv")}   # extras: own file
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(path, **arr)
        print(f"  {len(arr['assets'])} assets x {arr['ok'].shape[1]:,} bars", flush=True)
    def _rule(self):
        return {"5m": "5min", "1h": "1h", "1d": "1D"}[self.tf]

    def news(self):
        """The NEWS block (A, N, 10) of _news.py: headline sentiment, news bursts, macro tone, event days."""
        if not hasattr(self, "NEWS"):
            import _news
            self.NEWS = _news.features(self)
        return self.NEWS

    def extras(self):
        """Round-2 arrays (high, low, close, ATR, the CTREND block), built once next to a round-1 panel."""
        if hasattr(self, "CT"):
            return self
        path = OUT / f"extra_{self.market}_{self.tf}_{END}_v{VERSION}.npz"
        if not path.exists():
            print(f"building the {self.market} {self.tf} extras ...", flush=True)
            arr = arrays(_frames(self.market, self.tf), self.market, self.tf)
            assert list(arr["assets"]) == self.assets and len(arr["time_ns"]) == self.N, "extras do not match the panel"
            np.savez_compressed(path, **{k: arr[k] for k in ("hi", "lo", "cl", "atr", "CT")})
        with np.load(path) as z:
            for k in z.files:
                setattr(self, k, z[k])
        return self

    # ---- targets ----
    def targets(self, H, target="abs"):
        """(y_ret, y_vol, known) for horizon H; known[a, t]: both are defined (enough future bars).
        target "rel": y_ret minus the average over the assets known at that bar (which coin beats the others)."""
        if target == "rel":
            key = f"_tgrel{H}"
            if not hasattr(self, key):
                y, yv, known = self.targets(H)
                m = np.where(known, y, 0).sum(0) / np.maximum(known.sum(0), 1)
                setattr(self, key, (np.where(known, y - m[None], 0).astype(np.float32), yv, known))
            return getattr(self, key)
        key = f"_tg{H}"
        if not hasattr(self, key):
            lo = np.log(np.where(self.op > 0, self.op, np.nan))
            fwd = np.full_like(lo, np.nan)
            fwd[:, :-1 - H] = lo[:, 1 + H:] - lo[:, 1:-H]
            sc = self.vol * math.sqrt(H)
            y = fwd / sc
            r2 = np.concatenate([np.zeros((self.A, 1), np.float32), np.cumsum(self.r ** 2, 1)], 1)
            rv = np.full_like(lo, np.nan)
            rv[:, :-1 - H] = r2[:, 2 + H:] - r2[:, 2:-H] if H > 0 else 0
            yv = 0.5 * np.log(np.maximum(rv, 1e-12) / np.maximum(sc ** 2, 1e-12))
            known = self.ok & np.isfinite(y) & np.isfinite(yv)
            setattr(self, key, (np.clip(np.nan_to_num(y), -5, 5).astype(np.float32),
                                np.clip(np.nan_to_num(yv), -4, 3).astype(np.float32), known))
        return getattr(self, key)

    def at(self, when):
        import pandas as pd
        t = pd.Timestamp(when)
        return int(self.time.searchsorted(t if t.tzinfo else t.tz_localize("UTC")))

    def folds(self):
        """[(name, train_end, start, end)]: 4 validation folds + the lockbox (bar indices). Training data for a
        fold is every bar before train_end (= start minus an embargo, so no target reaches into the fold)."""
        lock = self.at(self.time[-1] - np.timedelta64(LOCKBOX_DAYS, "D"))
        first = int(np.argmax(self.ok.sum(0) >= min(3, self.A)))
        span = lock - first
        val = int(min(4 * self.bpy, 0.5 * span))
        starts = [lock - val + k * val // 4 for k in range(4)] + [lock]
        ends = starts[1:] + [self.N]
        emb = EMB
        out = [(f"val{k + 1}", s - emb, s, e) for k, (s, e) in enumerate(zip(starts[:4], ends[:4]))]
        out.append(("lockbox", lock - emb, lock, self.N))
        return out

    def folds4(self, scheme):
        """Round 4: more, shorter windows, each traded by a model trained only before it.
        "q2y": the last 2 years as 8 quarters (the day-trading plan); "h4y": the last 4 years as 8 half-years
        (the long-term plan). Even folds are the SEARCH set (the loop decides on them), odd folds the CHECK set
        (never used to decide; the overfitting stop watches it)."""
        years, k = {"q2y": (2, 8), "h4y": (4, 8)}[scheme]
        end = self.N
        first = int(np.argmax(self.ok.sum(0) >= min(3, self.A)))
        span = int(min(years * self.bpy, 0.8 * (end - first)))
        starts = [end - span + i * span // k for i in range(k)]
        ends = starts[1:] + [end]
        return [(f"{scheme}_{i + 1}", s_ - EMB, s_, e_) for i, (s_, e_) in enumerate(zip(starts, ends))]

    def regime(self, name):
        a, b, _ = REGIMES[name]
        s, e = self.at(a), self.at(b)
        return (name, s - 2 - 8 * 12, s, e)

    def label(self, i):
        return str(self.time[min(i, self.N - 1)])[:16]


_panels = {}


def panel(market, tf):
    if (market, tf) not in _panels:
        _panels[(market, tf)] = Panel(market, tf)
    return _panels[(market, tf)]


# ---- models ------------------------------------------------------------------------------------------
class Net(nn.Module):
    """A window of T bars x F features -> (y_ret, y_vol)."""

    def __init__(self, kind, n_in, units=64, T=48, inner=2):
        super().__init__()
        self.kind, self.units, self.T, self.inner, self.n_in = kind, units, T, inner, n_in
        if kind == "mlp":
            self.net = nn.Sequential(nn.Flatten(), nn.Linear(n_in * min(T, 16), units), nn.GELU(),
                                     nn.Linear(units, units), nn.GELU(), nn.Linear(units, 2))
        elif kind == "gru":
            self.rnn = nn.GRU(n_in, units, batch_first=True)
            self.head = nn.Linear(units, 2)
        elif kind == "cfc":
            from ncps.torch import CfC
            self.rnn = CfC(n_in, units, batch_first=True, return_sequences=False)
            self.head = nn.Linear(units, 2)
        else:                                                         # lif
            self.inp = nn.Linear(n_in, units)
            self.rec = nn.Linear(units, units, bias=False)
            nn.init.normal_(self.rec.weight, 0, 0.5 / units ** 0.5)
            self.log_beta = nn.Parameter(torch.full((units,), 2.0))
            self.log_k = nn.Parameter(torch.tensor(1.5))              # readout trace keeps ~80% per bar
            self.head = nn.Linear(units, 2)

    def forward(self, x):
        if self.kind == "mlp":
            return self.net(x[:, -min(self.T, 16):])
        if self.kind == "gru":
            y, _ = self.rnn(x)
            return self.head(y[:, -1])
        if self.kind == "cfc":
            y, _ = self.rnn(x)
            return self.head(y)
        B, T, _ = x.shape
        u = x.new_zeros(B, self.units); s = x.new_zeros(B, self.units); tr = x.new_zeros(B, self.units)
        beta, k = torch.sigmoid(self.log_beta), torch.sigmoid(self.log_k)
        cur, n_sp = self.inp(x), 0.0
        for t in range(T):
            cnt = 0
            for _ in range(self.inner):
                u = beta * u + cur[:, t] + self.rec(s)
                s = M.SPIKE(u - 1.0)
                u = u - s.detach()
                cnt = cnt + s
            tr = k * tr + (1 - k) * cnt / self.inner
            n_sp = n_sp + cnt.detach().sum()
        self.spikes = float(n_sp) / max(B, 1)                        # spikes per decision (whole window)
        return self.head(tr)

    def cost(self):
        """Multiply-adds and synaptic events per decision (one window of T bars)."""
        T, U, F = self.T, self.units, self.n_in
        if self.kind == "lif":
            return {"macs": T * F * U + 2 * U, "synops": int(getattr(self, "spikes", 0.0) * U)}
        if self.kind == "mlp":
            return {"macs": sum(p.numel() for p in self.parameters() if p.dim() >= 2), "synops": 0}
        rec = sum(p.numel() for n, p in self.named_parameters() if p.dim() >= 2 and not n.startswith("head"))
        return {"macs": T * rec + 2 * U, "synops": 0}


def _windows(Xf, a, t, T):
    """Xf (A, N, F) -> windows (B, T, F) ending at bars t of assets a (zeros before the first bar)."""
    tt = t[:, None] + np.arange(-T + 1, 1)[None]
    w = Xf[a[:, None], np.maximum(tt, 0)]
    w[tt < 0] = 0
    return w


def _sample(P, known, lo, hi, T, cap=None, seed=0, H=1):
    """(a, t) training pairs with lo <= t and t + H + 1 < hi (the target ends before hi)."""
    m = known.copy()
    m[:, :max(lo, T)] = False
    m[:, max(hi - H - 1, 0):] = False
    a, t = np.nonzero(m)
    if cap and len(a) > cap:
        k = np.sort(np.random.default_rng(seed).choice(len(a), cap, replace=False))
        a, t = a[k], t[k]
    return a, t


def _decisions(P, start, end, H):
    """Bars where the strategy decides (every H-th bar of the fold)."""
    return np.arange(start, min(end, P.N - 1), H)


_enc = {}


def _turbofan_encode():
    import importlib.util
    path = HERE.parent / "7_industrial_iot" / "_turbofan.py"
    spec = importlib.util.spec_from_file_location("_turbofan_enc", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.encode


def _inputs(P, cfg):
    """What the model reads, (A, N, F): the feature group, or for the spiking models with encode="delta" its
    level-crossing events (up / down channels per feature; the turbofan project's encoder, 7_industrial_iot)."""
    fi = [FEATS.index(f) for f in GROUPS[cfg["feats"]]]
    if cfg["feats"] == "all+news":
        return np.ascontiguousarray(np.concatenate([P.X[:, :, fi], P.news()], 2))
    if cfg.get("encode", "raw") != "delta" or cfg["model"] not in ("lif", "lsm"):
        return np.ascontiguousarray(P.X[:, :, fi])
    key = (P.market, P.tf, cfg["feats"])
    if key not in _enc:
        path = OUT / f"delta_{P.market}_{P.tf}_{cfg['feats']}_{END}_v{VERSION}.npy"
        if path.exists():
            _enc[key] = np.load(path).astype(np.float32)
        else:
            ev, _ = _turbofan_encode()(P.X[:, :, fi], "delta", delta=0.5, alpha=0.5)
            ev = np.minimum(ev, 8).astype(np.int8)
            np.save(path, ev)
            _enc[key] = ev.astype(np.float32)
    return _enc[key]


def train_nn(P, cfg, train_end, steps=None, verbose=False):
    kind, T, H = cfg["model"], cfg["T"], cfg["H"]
    fi = [FEATS.index(f) for f in GROUPS[cfg["feats"]]]
    path = OUT / "nets" / f"{_hash([VERSION, P.market, P.tf, END, train_end, {k: v for k, v in _mkey(cfg).items() if k != 'online'}])}.pt"
    torch.manual_seed(cfg["seed"])
    Xf = _inputs(P, cfg)
    net = Net(kind, Xf.shape[2], cfg["units"], T).to(DEV)
    y, yv, known = P.targets(H, cfg["target"])
    if path.exists():
        net.load_state_dict(torch.load(path, map_location=DEV))
        return net.eval(), fi
    a, t = _sample(P, known, 0, train_end, T, cap=600_000, seed=cfg["seed"], H=H)
    cut = np.quantile(t, 0.9)                                  # the last 10% of the training time: inner validation
    tr, va = np.flatnonzero(t < cut - H - 1), np.flatnonzero(t >= cut)
    va = va[np.random.default_rng(1).choice(len(va), min(len(va), 20_000), replace=False)]
    rng = np.random.default_rng(cfg["seed"])
    opt = torch.optim.AdamW(net.parameters(), lr=cfg["lr"], weight_decay=1e-4)
    steps = steps or {"lif": 800}.get(kind, 2500)
    B = 1024 if kind == "lif" else 512
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, cfg["lr"], total_steps=steps)


    def batch(ix):
        xb = torch.from_numpy(_windows(Xf, a[ix], t[ix], T)).to(DEV)
        yb = torch.from_numpy(np.stack([y[a[ix], t[ix]], yv[a[ix], t[ix]]], 1)).to(DEV)
        return xb, yb

    def loss_fn(out, yb):
        return Fnn.huber_loss(out[:, 0], yb[:, 0], delta=1.0) + 0.5 * Fnn.mse_loss(out[:, 1], yb[:, 1])

    best, best_sd = 1e9, None
    for k in range(steps):
        net.train()
        xb, yb = batch(rng.choice(tr, B))
        loss = loss_fn(net(xb), yb)
        opt.zero_grad(); loss.backward(); torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0); opt.step(); sched.step()
        if (k + 1) % 250 == 0:
            net.eval()
            with torch.no_grad():
                vl = np.mean([float(loss_fn(net(xv), yvb)) for xv, yvb in (batch(va[i:i + 2048]) for i in range(0, len(va), 2048))])
            if vl < best:
                best, best_sd = vl, {k_: v.detach().clone() for k_, v in net.state_dict().items()}
            if verbose:
                print(f"    step {k + 1}  train {loss.item():.4f}  inner-val {vl:.4f}", flush=True)
    net.load_state_dict(best_sd)
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(net.state_dict(), path)
    return net.eval(), fi


@torch.no_grad()
def _nn_predict(net, Xf, a, t, T):
    out = []
    for i in range(0, len(a), 4096):
        out.append(net(torch.from_numpy(_windows(Xf, a[i:i + 4096], t[i:i + 4096], T)).to(DEV)).cpu().numpy())
    return np.concatenate(out) if out else np.zeros((0, 2), np.float32)


class Reservoir:
    """A fixed random network driven by the features of every asset in parallel; only a ridge readout is learned.

    lsm: 300 LIF neurons, 20% inhibitory, 2 sub-steps per bar, readout on spike traces (SNN)
    esn: 300 leaky tanh units, spectral radius 0.9 (ANN)"""

    def __init__(self, kind, n_in, n=300, seed=0):
        g = torch.Generator().manual_seed(seed)
        self.kind, self.n, self.sub = kind, n, 2
        W = torch.rand(n, n, generator=g) * (torch.rand(n, n, generator=g) < 0.05)
        if kind == "lsm":
            W = W * 0.5
            W[:, torch.rand(n, generator=g) < 0.2] *= -2.5
            self.win = (torch.rand(n_in, n, generator=g) * 2 - 1) * 0.8
            self.bias = torch.rand(n, generator=g) * 0.4 + 0.3
        else:
            W = torch.randn(n, n, generator=g) * (torch.rand(n, n, generator=g) < 0.05)
            W *= 0.9 / torch.linalg.eigvals(W).abs().max()
            self.win = (torch.rand(n_in, n, generator=g) * 2 - 1) * 0.3
        self.W = W.to(DEV); self.win = self.win.to(DEV)
        if kind == "lsm":
            self.bias = self.bias.to(DEV)
        self.fan = (W != 0).sum(0).float().to(DEV)

    @torch.no_grad()
    def states(self, Xf, keep):
        """Run over all bars; returns {t: (A, n) state} for bars in `keep` (sorted array) and spikes per bar."""
        A, N, _ = Xf.shape
        X = torch.from_numpy(Xf).to(DEV)
        h = torch.zeros(A, self.n, device=DEV); s = torch.zeros(A, self.n, device=DEV); trc = torch.zeros(A, self.n, device=DEV)
        out = torch.zeros(len(keep), A, self.n, dtype=torch.float16, device=DEV)
        j, syn = 0, 0.0
        keep_set = np.zeros(N, bool); keep_set[keep] = True
        for t in range(N):
            cur = X[:, t] @ self.win
            if self.kind == "lsm":
                for _ in range(self.sub):
                    h = 0.9 * h + cur + self.bias + s @ self.W
                    s = (h > 1.0).float()
                    h = h * (1 - s)
                    trc = 0.85 * trc + s
                    if t % 97 == 0:
                        syn += float((s * self.fan).sum()) / A
                st = trc
            else:
                h = 0.5 * h + 0.5 * torch.tanh(h @ self.W + cur)
                st = h
            if keep_set[t]:
                out[j] = st.half(); j += 1
        self.synops = syn / max(len(range(0, N, 97)), 1)               # synaptic events per bar per asset
        return out.float().cpu().numpy()                                 # (len(keep), A, n)

    def cost(self, n_in):
        if self.kind == "lsm":
            return {"macs": n_in * self.n * self.sub + self.n, "synops": int(getattr(self, "synops", 0))}
        return {"macs": int((self.W != 0).sum()) + n_in * self.n + self.n, "synops": 0}


def _ridge(Z, Y, lam=1.0):
    Z1 = np.hstack([Z, np.ones((len(Z), 1), Z.dtype)])
    A = Z1.T @ Z1 + lam * len(Z) * 1e-3 * np.eye(Z1.shape[1])
    return np.linalg.solve(A, Z1.T @ Y)


def _ridge_pred(w, Z):
    return Z @ w[:-1] + w[-1]


def _tab(Xf, a, t, T):
    """Tabular view for ridge / trees: the last bar's features and their mean over the window."""
    w = _windows(Xf, a, t, min(T, 48))
    return np.concatenate([w[:, -1], w.mean(1)], 1)


_res_cache = {}


def predictions(P, cfg, fold, verbose=False):
    """Decision bars and the model's (y_ret, y_vol) predictions there: dict(t, mu, lv) arrays (A, n_dec).
    Cached on disk; online=1 updates the model during the fold on targets that have become known."""
    name, train_end, start, end = fold
    H, kind, T = cfg["H"], cfg["model"], cfg["T"]
    if int(cfg.get("seeds", 1)) > 1:                            # seed averaging: each seed is cached on its own
        outs = [predictions(P, dict(cfg, seed=cfg["seed"] + i, seeds=1), fold, verbose) for i in range(int(cfg["seeds"]))]
        return dict(outs[0], mu=np.mean([o["mu"] for o in outs], 0).astype(np.float32),
                    lv=np.mean([o["lv"] for o in outs], 0).astype(np.float32))
    key = _hash([VERSION, P.market, P.tf, END, fold, _mkey(cfg)])
    path = OUT / "pred" / f"{key}.npz"
    if path.exists():
        with np.load(path) as z:
            return {k: z[k] for k in z.files}
    dec = _decisions(P, start, end, H)
    y, yv, known = P.targets(H, cfg["target"])
    A = P.A
    a_all = np.repeat(np.arange(A), len(dec)); t_all = np.tile(dec, A)
    mu = np.zeros((A, len(dec)), np.float32); lv = np.zeros((A, len(dec)), np.float32)
    ops = {"macs": 0, "synops": 0}
    fi = [FEATS.index(f) for f in GROUPS[cfg["feats"]]]
    Xf = _inputs(P, cfg)
    if kind in ("perfect", "shuffled"):
        mu = y[:, dec].copy()
        lv = yv[:, dec].copy()
        if kind == "shuffled":
            rng = np.random.default_rng(cfg["seed"])
            mu = rng.permutation(mu.ravel()).reshape(mu.shape)
    elif kind == "buyhold":
        mu[:] = 1.0
    elif kind == "random":
        mu = np.random.default_rng(cfg["seed"] + start).standard_normal(mu.shape).astype(np.float32)
    elif kind in ("momentum", "vmom"):                            # vmom: + crash protection in the backtest
        mu = P.X[:, dec, FEATS.index("r64")] * 0.1
    elif kind == "overnight":                                     # hold the index ETFs from the close to the open
        mu[:] = -9.0
        for a_ in ("SPY", "QQQ"):
            if a_ in P.assets:
                mu[P.assets.index(a_)] = 1.0
    elif kind == "ctrend":
        mu = _ctrend(P, cfg, dec)
    elif kind == "pead":
        mu = _pead(P, dec)
    elif kind == "ens":
        mu, lv, ops = _ensemble(P, cfg, fold)
    elif kind == "meanrev":
        mu = -P.X[:, dec, FEATS.index("r4")] * 0.1
    elif kind == "trend":                                         # time-series momentum: EMA50 above EMA200
        mu = P.X[:, dec, FEATS.index("trend")] * 0.2
    elif kind == "rsi_pullback":                                  # hermes-trading v01: a dip (low RSI) in an uptrend
        tr, rs = P.X[:, dec, FEATS.index("trend")], P.X[:, dec, FEATS.index("rsi")]
        mu = np.where(tr > 0, np.maximum(-rs - 0.5, 0), 0.0).astype(np.float32)
    elif kind in ("godmode", "godmode_x"):                        # the Godmode oscillator (_godmode.py, godmodealgo.com)
        import _godmode
        mu = _godmode.predict(P, dec, kind)
    elif kind in FIT_KINDS:
        a, t = _sample(P, known, 0, train_end, T, cap=400_000, seed=cfg["seed"], H=H)
        Z = _tab(Xf, a, t, T)
        Zd = _tab(Xf, a_all, t_all, T)
        if kind == "ridge":
            w = _ridge(Z.astype(np.float64), np.stack([y[a, t], yv[a, t]], 1).astype(np.float64))
            p = _ridge_pred(w, Zd)
            ops = {"macs": 2 * Z.shape[1] + 2 * len(fi) * min(T, 48), "synops": 0}
            if cfg["online"]:
                p = _online_refit(P, cfg, Xf, y, yv, known, dec, a, t, Z, w, p, train_end)
        else:
            from sklearn.ensemble import HistGradientBoostingRegressor as HGB
            k = np.random.default_rng(0).choice(len(a), min(len(a), 250_000), replace=False)
            p = np.zeros((len(a_all), 2), np.float32)
            for j, tg in enumerate((y[a[k], t[k]], yv[a[k], t[k]])):
                m = HGB(max_iter=300, learning_rate=0.05, max_leaf_nodes=31, min_samples_leaf=200,
                        early_stopping=True, validation_fraction=0.1, random_state=cfg["seed"]).fit(Z[k], tg)
                p[:, j] = m.predict(Zd)
            ops = {"macs": 300 * 5 * 2, "synops": 0}                     # ~5 comparisons per tree per target
        mu, lv = p[:, 0].reshape(A, -1), p[:, 1].reshape(A, -1)
    elif kind in RES_KINDS:
        stride = 1 if P.N < 200_000 else max(1, H)
        grid = np.arange(0, P.N, stride)
        keep = np.union1d(grid, dec)
        ck = (P.market, P.tf, kind, cfg["feats"], cfg.get("encode"), cfg["seed"], stride, len(keep), int(dec[0]) if len(dec) else 0)
        res = Reservoir(kind, Xf.shape[2], seed=cfg["seed"])
        if ck not in _res_cache:
            _res_cache.clear()
            _res_cache[ck] = (keep, res.states(np.ascontiguousarray(Xf), keep), getattr(res, "synops", 0))
        keep, S, syn = _res_cache[ck]
        res.synops = syn
        pos = {int(v): i for i, v in enumerate(keep)}
        a, t = _sample(P, known, 0, train_end, 1, H=H)
        on = np.isin(t, keep)
        a, t = a[on], t[on]
        if len(a) > 400_000:
            k = np.sort(np.random.default_rng(0).choice(len(a), 400_000, replace=False)); a, t = a[k], t[k]
        Z = np.concatenate([S[[pos[int(v)] for v in t], a], Xf[a, t]], 1)
        w = _ridge(Z.astype(np.float64), np.stack([y[a, t], yv[a, t]], 1).astype(np.float64), lam=3.0)
        Zd = np.concatenate([S[[pos[int(v)] for v in t_all], a_all], Xf[a_all, t_all]], 1)
        p = _ridge_pred(w, Zd)
        if cfg["online"]:
            p = _online_refit(P, cfg, Xf, y, yv, known, dec, a, t, Z, w, p, train_end,
                              feat=lambda aa, tt: np.concatenate([S[[pos[int(v)] for v in tt], aa], Xf[aa, tt]], 1),
                              keep=keep)
        mu, lv = p[:, 0].reshape(A, -1), p[:, 1].reshape(A, -1)
        ops = res.cost(Xf.shape[2])
    else:
        net, fi = train_nn(P, cfg, train_end, verbose=verbose)
        if cfg["online"]:
            p = _online_nn(P, cfg, net, np.ascontiguousarray(Xf), y, yv, known, dec, train_end)
        else:
            p = _nn_predict(net, np.ascontiguousarray(Xf), a_all, t_all, T)
            p = np.stack([p[:, 0].reshape(A, -1), p[:, 1].reshape(A, -1)], 0)
        mu, lv = p[0], p[1]
        ops = net.cost()
    out = {"t": dec, "mu": mu.astype(np.float32), "lv": lv.astype(np.float32),
           "macs": np.array(ops["macs"]), "synops": np.array(ops["synops"])}
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, **out)
    return out


def _chunk(P):
    return max(1, int(round(P.bpy / 52)))                       # about one week of bars


def _online_refit(P, cfg, Xf, y, yv, known, dec, a0, t0, Z0, w, p, train_end, feat=None, keep=None):
    """Readout models learning on the go: every week, refit the ridge readout on the training data plus every
    target that has become known since, the new weeks weighted 3x."""
    feat = feat or (lambda aa, tt: _tab(Xf, aa, tt, cfg["T"]))
    A, H = P.A, cfg["H"]
    p = p.reshape(A, len(dec), 2).copy()
    ch = _chunk(P)
    k0 = np.random.default_rng(0).choice(len(a0), min(len(a0), 100_000), replace=False)
    Zb, Yb = Z0[k0], np.stack([y[a0[k0], t0[k0]], yv[a0[k0], t0[k0]]], 1)
    for j0 in range(0, len(dec), max(1, ch // cfg["H"])):
        now = dec[j0]
        if j0 > 0:
            a, t = _sample(P, known, train_end, now, 1, H=H)
            if keep is not None:
                on = np.isin(t, keep); a, t = a[on], t[on]
            if len(a) > 20:
                if len(a) > 50_000:
                    k = np.random.default_rng(j0).choice(len(a), 50_000, replace=False); a, t = a[k], t[k]
                Zn = feat(a, t)
                Yn = np.stack([y[a, t], yv[a, t]], 1)
                Z = np.concatenate([Zb, Zn, Zn, Zn]); Y = np.concatenate([Yb, Yn, Yn, Yn])
                w = _ridge(Z.astype(np.float64), Y.astype(np.float64))
        j1 = min(len(dec), j0 + max(1, ch // cfg["H"]))
        aa = np.repeat(np.arange(A), j1 - j0); tt = np.tile(dec[j0:j1], A)
        p[:, j0:j1] = _ridge_pred(w, feat(aa, tt)).reshape(A, j1 - j0, 2)
    return p.reshape(-1, 2)


def _online_nn(P, cfg, net, Xf, y, yv, known, dec, train_end, steps=20, lr=3e-4, recent_weeks=6):
    """Networks learning on the go (as the race cars do): every week, a few Adam steps on the last six weeks'
    examples whose outcome is now known; the copy keeps changing through the fold."""
    import copy
    net = copy.deepcopy(net).to(DEV)
    opt = torch.optim.Adam(net.parameters(), lr=lr)
    A, H, T = P.A, cfg["H"], cfg["T"]
    mu = np.zeros((A, len(dec)), np.float32); lv = np.zeros((A, len(dec)), np.float32)
    step = max(1, _chunk(P) // H)
    rng = np.random.default_rng(cfg["seed"])
    for j0 in range(0, len(dec), step):
        now = dec[j0]
        if j0 > 0:
            a, t = _sample(P, known, max(0, now - recent_weeks * _chunk(P)), now, T, H=H)
            if len(a) > 64:
                net.train()
                for _ in range(steps):
                    ix = rng.choice(len(a), min(256, len(a)))
                    xb = torch.from_numpy(_windows(Xf, a[ix], t[ix], T)).to(DEV)
                    yb = torch.from_numpy(np.stack([y[a[ix], t[ix]], yv[a[ix], t[ix]]], 1)).to(DEV)
                    out = net(xb)
                    loss = Fnn.huber_loss(out[:, 0], yb[:, 0]) + 0.5 * Fnn.mse_loss(out[:, 1], yb[:, 1])
                    opt.zero_grad(); loss.backward(); torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0); opt.step()
                net.eval()
        j1 = min(len(dec), j0 + step)
        aa = np.repeat(np.arange(A), j1 - j0); tt = np.tile(dec[j0:j1], A)
        p = _nn_predict(net, Xf, aa, tt, T)
        mu[:, j0:j1] = p[:, 0].reshape(A, -1); lv[:, j0:j1] = p[:, 1].reshape(A, -1)
    return np.stack([mu, lv], 0)


def _pead(P, dec, hold_days=20):
    """Post-earnings drift: for 20 trading days after an earnings release (a burst of the stock's earnings
    headlines), hold the stocks whose price reaction and news on the day were both positive."""
    import re as _re
    import _news
    P.extras()
    df = _news.headlines()
    mu = np.zeros((P.A, len(dec)), np.float32)
    if not len(df):
        return mu
    pat = _re.compile(r"earnings|\bEPS\b|quarterly results|Q[1-4] (results|revenue|sales)|beats estimates|misses estimates", _re.I)
    m = df["headline"].str.contains(pat, na=False)
    e = df[m]
    day = e["created_at"].dt.floor("D")
    bpd = P.bpy / 252
    for i, a in enumerate(P.assets):
        ea = e[e["symbols"].fillna("").str.split("|").apply(lambda s: a in s)]
        if not len(ea):
            continue
        g = ea.groupby(ea["created_at"].dt.floor("D"))["score"].agg(["count", "mean"])
        g = g[g["count"] >= 3]
        for d, row in g.iterrows():
            t0 = int(P.time.searchsorted(d))                         # the first bar of the release day
            t1 = int(P.time.searchsorted(d + np.timedelta64(1, "D")))
            if t0 < 2 or t1 >= P.N:
                continue
            react = P.cl[i, t1 - 1] / max(P.cl[i, t0 - 1], 1e-12) - 1    # close before -> close of the day
            if react > 0 and row["mean"] > 0:
                hold = np.flatnonzero((dec >= t1 - 1) & (dec < t1 - 1 + int(hold_days * max(bpd, 1))))
                mu[i, hold] = 1.0 + float(row["mean"])
    return mu


_ct_cache = {}


def _csz(Z, m):
    """Cross-sectional z-score of Z (A, K) over the assets in mask m (others -> 0)."""
    out = np.zeros_like(Z)
    if m.sum() >= 2:
        mu, sd = Z[m].mean(0), Z[m].std(0) + 1e-6
        out[m] = (Z[m] - mu) / sd
    return out


def ctrend_betas(P, H):
    """CTREND (Fieberg et al., JFQA): at every H-th bar, a cross-sectional ridge regression of the coins' relative
    returns over the next H bars on their (cross-sectionally standardised) indicators. Returns the regression dates,
    the date each one's outcome is known, and the coefficients (dates, K+1)."""
    key = (P.market, P.tf, H)
    if key not in _ct_cache:
        P.extras()
        y, _, known = P.targets(H, "rel")
        dates = np.arange(300, P.N - H - 2, H)
        K = P.CT.shape[2]
        B, ok = np.zeros((len(dates), K + 1)), np.zeros(len(dates), bool)
        for i, d in enumerate(dates):
            m = known[:, d] & P.ok[:, d]
            if m.sum() < 5:
                continue
            Z = _csz(P.CT[:, d].astype(np.float64), m)[m]
            B[i] = _ridge(Z, y[m, d].astype(np.float64), lam=50.0)
            ok[i] = True
        _ct_cache[key] = (dates, dates + H + 1, B, ok)
    return _ct_cache[key]


def _ctrend(P, cfg, dec):
    """Prediction at each decision with the average coefficients of every regression whose outcome is known by then
    (expanding window: training years plus the weeks of the fold already past; nothing from the future)."""
    H = cfg["H"]
    mu = np.zeros((P.A, len(dec)), np.float32)
    if P.A < 5:
        return mu
    dates, known_at, B, ok = ctrend_betas(P, H)
    cs = np.cumsum(B * ok[:, None], 0)
    cn = np.cumsum(ok)
    for j, t in enumerate(dec):
        i = int(np.searchsorted(known_at, t, side="right")) - 1
        if i < 0 or cn[i] < 20:
            continue
        beta = cs[i] / cn[i]
        m = P.ok[:, t]
        Z = _csz(P.CT[:, t].astype(np.float64), m)
        mu[:, j] = np.where(m, Z @ beta[:-1] + beta[-1], 0.0)
    return mu


def _ensemble(P, cfg, fold):
    """Average of the members' predictions, each divided by its own running RMS (known so far only)."""
    members = [m for m in str(cfg["members"]).split("+") if m]
    mus, lvs, macs, syn = [], [], 0, 0
    for m in members:
        pm = predictions(P, dict(cfg, model=m, members="", encode="raw"), fold)
        x = pm["mu"].astype(np.float64)
        rms = np.sqrt(np.maximum(np.cumsum((x ** 2).mean(0)) / np.arange(1, x.shape[1] + 1), 1e-12))
        rms = np.maximum.accumulate(np.r_[rms[:20].max() if len(rms) else 1.0, rms[1:]]) if len(rms) else rms
        mus.append(x / rms[None]); lvs.append(pm["lv"])
        macs += int(pm["macs"]); syn += int(pm["synops"])
    return (np.mean(mus, 0).astype(np.float32), np.mean(lvs, 0).astype(np.float32), {"macs": macs, "synops": syn})


_jm_cache = {}


def _jm_feats(r, bpd):
    """Regime features of the leader (BTC / SPY) from log returns: EWM return, downside deviation and Sortino over
    ~10 and ~21 days (Shu, Yu & Mulvey 2024)."""
    import pandas as pd
    s = pd.Series(r.astype(np.float64))
    out = []
    for days in (10, 21):
        hl = max(1.0, days * bpd)
        m = s.ewm(halflife=hl).mean()
        dd = np.sqrt((s.clip(upper=0) ** 2).ewm(halflife=hl).mean()) + 1e-9
        out += [m.values, np.log(dd.values), np.clip((m / dd).values, -5, 5)]
    return np.stack(out, 1)


def _jm_forward(Z, theta, lam):
    """Causal state at every step: the forward pass of the jump-penalised dynamic programme, no backtracking."""
    K = len(theta)
    V = np.zeros(K)
    st = np.zeros(len(Z), int)
    pen = lam * (1 - np.eye(K))
    for t in range(len(Z)):
        c = ((Z[t][None] - theta) ** 2).sum(1)
        V = c + (V[:, None] + pen).min(0) if t else c
        V -= V.min()
        st[t] = int(np.argmin(V))
    return st


def jump_regime(P, train_end, lam=50.0, iters=10):
    """Statistical jump model (Nystrup et al. 2020; Shu, Yu & Mulvey 2024): two regimes of the leader's return
    features, fitted on the training bars only (k-means-like centroids with a penalty for every switch, solved by
    dynamic programming). Returns bear (N,) bool: the causal state at each bar is the low-return regime."""
    key = (P.market, P.tf, int(train_end), lam)
    if key in _jm_cache:
        return _jm_cache[key]
    lead = P.assets.index(REF[P.market]) if REF[P.market] in P.assets else 0
    bpd = P.bpy / 365.25
    step = max(1, int(round(bpd)))                               # one point per day
    F = _jm_feats(P.r[lead], bpd)
    tr = slice(0, max(train_end, 10))
    mu_, sd_ = F[tr].mean(0), F[tr].std(0) + 1e-9
    Z = (F - mu_) / sd_
    Zd = Z[:train_end:step]
    order = np.argsort(Zd[:, 0])
    theta = np.stack([Zd[order[: len(order) // 2]].mean(0), Zd[order[len(order) // 2:]].mean(0)])
    for _ in range(iters):                                       # coordinate descent: states (Viterbi), then centroids
        K, n = 2, len(Zd)
        cost = ((Zd[:, None] - theta[None]) ** 2).sum(2)
        V, back = cost[0].copy(), np.zeros((n, K), int)
        pen = lam * (1 - np.eye(K))
        for t in range(1, n):
            tot = V[:, None] + pen
            back[t] = tot.argmin(0)
            V = cost[t] + tot.min(0)
        s_ = np.zeros(n, int); s_[-1] = int(V.argmin())
        for t in range(n - 1, 0, -1):
            s_[t - 1] = back[t, s_[t]]
        new = np.stack([Zd[s_ == k].mean(0) if (s_ == k).any() else theta[k] for k in range(2)])
        if np.allclose(new, theta):
            break
        theta = new
    bear_k = int(np.argmin(theta[:, 0]))
    _jm_cache[("params",) + key] = (theta, mu_, sd_, bear_k, lam)
    daily = _jm_forward(Z[::step], theta, lam) == bear_k
    bear = np.repeat(daily, step)[:P.N]
    if len(bear) < P.N:
        bear = np.r_[bear, np.full(P.N - len(bear), bear[-1])]
    _jm_cache[key] = bear
    return bear


BREADTH_MIN = 0.40


def breadth_bear(P, thr=BREADTH_MIN):
    """Bear (N,) bool: fewer than `thr` of the S&P 1500 closed above their 200-day average on the previous trading day
    (account B's universe data, _universe.py). Markets other than US stocks: never bear."""
    if P.market not in EQUITY:
        return np.zeros(P.N, bool)
    import pandas as pd
    import _universe as U
    c = U.wide("close")
    ma = c.rolling(200, min_periods=180).mean()
    b = (c > ma).astype(float).where(ma.notna()).mean(axis=1)
    b.index = pd.to_datetime(b.index).tz_localize("UTC") + pd.Timedelta(days=1)   # known after that day's close
    v = b.reindex(P.time, method="ffill").to_numpy()
    return np.nan_to_num(v, nan=1.0) < thr


def crypto_score(P):
    """The crypto-regime-analyzer skill's 0-100 regime score (100 = risk-on), from our own panel, causal per bar:
    BTC trend 25 (above the 50 / 200-day averages, the 200-day rising), alt breadth 20 (coins above their 200-day),
    funding 15 (healthy when mildly positive, contrarian at extremes), drawdown 15 (BTC vs its 1-year high),
    30-day momentum breadth 10. BTC dominance (15) needs market caps we do not have: its weight is redistributed.
    Non-crypto markets: 100 (never bear)."""
    if P.market not in ("crypto", "scalp"):
        return np.full(P.N, 100.0)
    import pandas as pd
    P.extras()
    bpd = max(1, int(round(P.bpy / 365.25)))
    c = pd.DataFrame(P.cl.T)
    ma = lambda n: c.rolling(n * bpd, min_periods=int(0.9 * n * bpd)).mean()
    m50, m200 = ma(50), ma(200)
    b = P.assets.index("BTC") if "BTC" in P.assets else 0
    btc, b50, b200 = c[b], m50[b], m200[b]
    trend = ((btc > b50).astype(float) + (btc > b200).astype(float) + (b200.diff(20 * bpd) > 0).astype(float)) / 3
    breadth = (c > m200).where(m200.notna()).mean(axis=1)
    fund = pd.Series(np.nanmean(np.where(P.fund != 0, P.fund, np.nan), 0) if hasattr(P, "fund") else np.zeros(P.N))
    f = fund.rolling(7 * bpd, min_periods=1).mean() * 3 * 365 / bpd          # roughly a yearly rate
    fs = np.where(f < 0, 0.4, np.where(f < 0.15, 1.0, np.where(f < 0.40, 0.6, 0.2)))
    dd = 1 - btc / btc.rolling(365 * bpd, min_periods=30 * bpd).max()
    ds = (1 - dd / 0.5).clip(0, 1)
    mom = (c / c.shift(30 * bpd) - 1 > 0).where(c.shift(30 * bpd).notna()).mean(axis=1)
    w = np.array([25, 20, 15, 15, 10], float)
    parts = np.stack([np.asarray(x, dtype=float) for x in (trend, breadth, fs, ds, mom)])
    ok = np.isfinite(parts)
    score = 100 * np.nansum(parts * w[:, None], 0) / np.maximum((ok * w[:, None]).sum(0), 1e-9)
    return np.where(ok.any(0), score, 100.0)


def jump_live(P, r_leader):
    """The regime now: the jump model fitted on the whole frozen panel, run forward over a live window of the
    leader's log returns. True = bear."""
    key = (P.market, P.tf, int(P.N - 1), 50.0)
    if ("params",) + key not in _jm_cache:
        jump_regime(P, P.N - 1)
    theta, mu_, sd_, bear_k, lam = _jm_cache[("params",) + key]
    bpd = P.bpy / 365.25
    step = max(1, int(round(bpd)))
    Z = (_jm_feats(r_leader, bpd) - mu_) / sd_
    return bool(_jm_forward(Z[::-1][::step][::-1], theta, lam)[-1] == bear_k)


LADDER = ((1.0, 0.5), (2.0, 0.3))                    # (target in R, share of the ORIGINAL position closed there)


def _exit_ladder(P, W, g, dec, start, n, cfg):
    """Take-profit ladder as signal groups send it (Cornix-style), per long position, bar by bar on high / low:
    R = stop distance = stop_atr x ATR (1.5 ATR if unset); TP1 at +1R closes 50% and moves the stop to the entry
    (breakeven); TP2 at +2R closes 30%; the last 20% rides with a trailing stop 1R below its highest high ("ladder"),
    or the stop climbs to the previous target ("moving"). Within one bar the stop is checked first (cautious); a gap
    through the stop exits at the open. W and g are rewritten in place: the bar's return becomes the blend of the
    parts closed during it, and the weight after it shrinks to what is left."""
    k_stop = cfg.get("stop_atr") or 1.5
    mode = cfg["exit_plan"]
    for j, t in enumerate(dec):
        a0 = t - start
        a1 = (dec[j + 1] - start) if j + 1 < len(dec) else n
        for a in np.flatnonzero(W[:, a0] > 1e-9):
            w0 = W[a, a0]
            entry, at = float(P.op[a, t + 1]) if t + 1 < P.N else 0.0, float(P.atr[a, t])
            if entry <= 0 or at <= 0:
                continue
            R = k_stop * at * entry
            stop, peak, left, nxt = entry - R, entry, 1.0, 0
            for i in range(a0, min(a1, n)):
                k = start + i + 1                                 # the price bar held: open k -> open k+1
                if k >= P.N or W[a, i] <= 0:
                    break
                op_, hi_, lo_ = float(P.op[a, k]), float(P.hi[a, k]), float(P.lo[a, k])
                op_next = float(P.op[a, min(k + 1, P.N - 1)])
                if op_ <= 0:
                    break
                start_left, parts = left, 0.0
                if lo_ <= stop:                                   # stopped out: everything that is left
                    px = min(stop, op_)
                    parts += left * (px / op_ - 1)
                    left = 0.0
                else:
                    while nxt < len(LADDER) and hi_ >= entry + LADDER[nxt][0] * R:
                        tp = entry + LADDER[nxt][0] * R
                        q = min(LADDER[nxt][1], left)
                        parts += q * (max(tp, op_) / op_ - 1)
                        left -= q
                        nxt += 1
                        stop = entry if nxt == 1 or mode == "ladder" else entry + LADDER[nxt - 2][0] * R
                    peak = max(peak, hi_)
                    if mode == "ladder" and nxt == len(LADDER):
                        stop = max(stop, peak - R)                # the runner trails 1R under the highest high
                    parts += left * (op_next / op_ - 1)
                g[a, i] = parts / max(start_left, 1e-12)          # per unit still held at the bar's start
                W[a, i] = w0 * start_left
                if left <= 1e-9:
                    W[a, i + 1:a1] = 0
                    break


def fee_rate(P, cfg):
    """Cost per side (fraction of the traded value) of the chosen fee tier.
    crypto: taker 0.10% + 0.02% spread / slippage; "low": paid in BNB (0.075%) + 0.02%; "maker": 0.075% on limit
    orders that fill (see backtest), else taker. stocks: "taker" 0.03% (cautious); "low" / "maker": no commission
    (Alpaca) + half the typical spread (SPY / QQQ 0.5 bp, other stocks 2 bp) + the SEC fee on sales."""
    tier = cfg.get("fees", "taker")
    if P.market in EQUITY:
        if tier == "taker":
            return np.full(P.A, 0.0003)
        return np.array([0.00005 if a in TIGHT else 0.0002 for a in P.assets]) + 0.000015
    return np.full(P.A, {"taker": 0.0012, "low": 0.00095, "maker": 0.00095}[tier])


# ---- strategy, risk, money -------------------------------------------------------------------------------
def primary(P, t, name):
    """Meta-labelling (Lopez de Prado 2018): a simple rule says which assets may be bought at all; the model only
    chooses among them and sizes them. None: every asset is allowed."""
    if name in (None, "none"):
        return None
    f = {"trend": "trend", "momentum": "r64"}[name]
    return P.X[:, t, FEATS.index(f)] > 0


def weights(mu, lv, ok, vol, H, cfg, bpy=None, cost=None):
    """Target weights (A,) at one decision from predictions; hard caps from RISK. vol_target (yearly, e.g. 0.4):
    scale the whole book down when the predicted volatility of the positions (assumed fully correlated, the
    cautious case in a crash) is above it."""
    s = np.where(ok, mu, np.nan)
    A = len(s)
    w = np.zeros(A)
    if cfg.get("cost_gate") and cost is not None:                # trade only if the expected move beats the fees
        exp_move = np.abs(np.nan_to_num(s)) * vol * math.sqrt(H)
        s = np.where(exp_move > cfg["cost_gate"] * 2 * np.asarray(cost), s, np.nan)
    if cfg["direction"] == "long":
        cand = np.flatnonzero(np.nan_to_num(s, nan=-9) > cfg["thr"])
        cand = cand[s[cand] > -8]                                 # -9 = never (the overnight model's other stocks)
        score = s
    else:
        cand = np.flatnonzero(np.abs(np.nan_to_num(s)) > max(cfg["thr"], 1e-9))
        score = np.abs(s)
    if not len(cand):
        return w
    k = A if cfg["top_k"] in (0, "all") else int(cfg["top_k"])
    cand = cand[np.argsort(-score[cand])][:k]
    sig = vol[cand] * math.sqrt(H) * np.exp(np.clip(lv[cand], -3, 3))
    raw = {"equal": np.ones(len(cand)), "invvol": 1 / np.maximum(sig, 1e-6),
           "signal": np.abs(s[cand])}[cfg["sizing"]]
    raw = raw / raw.sum()
    sign = np.sign(s[cand]) if cfg["direction"] != "long" else 1.0
    w[cand] = np.minimum(raw, RISK["max_weight"]) * sign
    if cfg.get("vol_target") and bpy:
        book = float((np.abs(w[cand]) * sig).sum() / math.sqrt(H) * math.sqrt(bpy))
        w *= min(1.0, cfg["vol_target"] / max(book, 1e-9))
    return w


def backtest(P, pred, cfg, start, end, surprise_gain=None, train_end=None):
    """Money from decisions: bar-by-bar net returns of the portfolio between start and end, with costs, funding
    (long-short) and the hard risk rules. Returns dict(ret, gross, turnover, killed, w_at, eq)."""
    H = cfg["H"]
    dec, mu, lv = pred["t"], pred["mu"], pred["lv"]
    y, yv, known = P.targets(H, cfg.get("target", "abs"))
    A = P.A
    n = end - start
    W = np.zeros((A, n))
    scale = np.ones(len(dec))
    if cfg.get("surprise"):                                      # trade smaller when the model is surprised
        err = np.zeros(len(dec))
        for j, t in enumerate(dec):
            m = known[:, t]
            err[j] = np.mean((mu[m, j] - y[m, t]) ** 2) if m.any() else np.nan
        e = np.nan_to_num(err, nan=np.nanmean(err) if np.isfinite(err).any() else 1.0)
        lag = max(1, int(np.ceil((H + 1) / H)))                   # an error is known H+1 bars later
        e = np.concatenate([np.full(lag, e[:lag].mean()), e[:-lag]]) if len(e) > lag else e
        slow = np.array([e[:j + 1].mean() for j in range(len(e))])
        fast = np.convolve(e, np.ones(10) / 10, "full")[:len(e)]
        scale = np.clip(slow / np.maximum(fast, 1e-9), 0.25, 1.0)
    wd = np.zeros((A, len(dec)))
    band = cfg.get("band", 0) or 0
    rate = fee_rate(P, cfg)
    reg = cfg.get("regime", "none")
    if reg.startswith("breadth"):                                 # the market-breadth skill's idea, our own data
        bear = breadth_bear(P)
    elif reg.startswith("cscore"):                                # the crypto-regime-analyzer skill's score
        bear = crypto_score(P) < 40
    else:
        bear = jump_regime(P, train_end if train_end is not None else start) if reg != "none" else None
    for j, t in enumerate(dec):
        okj = P.ok[:, t]
        pm = primary(P, t, cfg.get("primary"))
        if pm is not None:
            okj = okj & pm
        w = weights(mu[:, j], lv[:, j], okj, P.vol[:, t], H, cfg, P.bpy, cost=rate) * scale[j]
        if bear is not None and bear[t]:                          # the jump model / breadth says bear: out (or 30%)
            w = w * (0.3 if reg.endswith("_soft") else 0.0)
        if cfg.get("news_filter"):                                # a burst of bad news: drop the asset; a burst of
            NW = P.news()                                         # bad news everywhere: halve the book
            w = np.where(NW[:, t, 2] > 0, 0.0, w)
            if NW[0, t, 3] < -0.3 and NW[0, t, 4] > 2:
                w = w * 0.5
        if cfg.get("calendar_gate"):
            NW = P.news()
            if NW[0, t, 6] or NW[0, t, 7] or NW[0, t, 8]:         # FOMC / CPI / jobs report on the day traded
                w = w * 0.5
        if band and j:                                            # no-trade band: small changes are not worth the fee
            prev = wd[:, j - 1] * P.ok[:, t]
            keep = np.abs(w - prev) < band
            w = np.where(keep, prev, w)
            g = np.abs(w).sum()
            if g > RISK["max_gross"]:
                w *= RISK["max_gross"] / g
        wd[:, j] = w
    for j, t in enumerate(dec):
        a0 = t - start
        a1 = (dec[j + 1] - start) if j + 1 < len(dec) else n
        W[:, a0:a1] = wd[:, j][:, None]
    W[~P.ok[:, start:end]] = 0                                    # never hold what cannot be traded
    held = P.time[start:end]
    nxt_t = P.time[np.minimum(np.arange(start, end) + 2, P.N - 1)]     # the bar held runs open t+1 -> open t+2
    if cfg.get("session", "all") != "all":                        # trade only some hours (UTC)
        lo_h, hi_h = SESSIONS[cfg["session"]]
        hr = P.time[np.minimum(np.arange(start, end) + 1, P.N - 1)].hour
        W[:, ~((hr >= lo_h) & (hr < hi_h))] = 0
    if cfg.get("style") in ("intraday", "scalp"):                  # flat by the day's end: no position over midnight
        cross = nxt_t.normalize() != P.time[np.minimum(np.arange(start, end) + 1, P.N - 1)].normalize()
        W[:, np.asarray(cross)] = 0
    if cfg.get("max_hold"):                                       # swing / scalp: no position older than max_hold bars
        mh = int(cfg["max_hold"])
        for j, t in enumerate(dec):
            a0 = t - start
            a1 = (dec[j + 1] - start) if j + 1 < len(dec) else n
            if a1 - a0 > mh:
                W[:, a0 + mh:a1] = 0
    del held
    g = P.g[:, start:end].astype(np.float64)
    sv = cfg.get("self_vol") or (0.15 if cfg["model"] == "vmom" else 0)
    if sv:                                                        # volatility-managed: scale by the book's own risk
        raw = (W * g).sum(0)
        look = int(30 * P.bpy / 365.25)
        c1, c2 = np.r_[0, np.cumsum(raw)], np.r_[0, np.cumsum(raw ** 2)]
        for j, t in enumerate(dec):
            a0 = t - start
            a1 = (dec[j + 1] - start) if j + 1 < len(dec) else n
            k0 = max(0, a0 - look)
            if a0 - k0 < look // 6:
                continue
            m_ = (c1[a0] - c1[k0]) / (a0 - k0)
            v_ = max((c2[a0] - c2[k0]) / (a0 - k0) - m_ ** 2, 1e-12)
            W[:, a0:a1] *= min(1.0, sv / (math.sqrt(v_ * P.bpy)))
            wd[:, j] *= min(1.0, sv / (math.sqrt(v_ * P.bpy)))
    rate_m = np.repeat(rate[:, None], n, 1)
    if cfg.get("stop_atr") or cfg.get("target_atr") or cfg.get("fees") == "maker" or cfg.get("exit_plan", "single") != "single":
        P.extras()
    if cfg.get("stop_atr") or cfg.get("target_atr"):             # triple barrier: ATR stop, ATR target, the horizon
        ks, kt = cfg.get("stop_atr") or 0, cfg.get("target_atr") or 0
        for j, t in enumerate(dec):
            a0 = t - start
            a1 = (dec[j + 1] - start) if j + 1 < len(dec) else n
            for a in np.flatnonzero(np.abs(W[:, a0]) > 1e-9):
                sgn = np.sign(W[a, a0])
                entry, at = float(P.op[a, t + 1]), float(P.atr[a, t])
                if entry <= 0 or at <= 0:
                    continue
                k = np.arange(start + a0 + 1, min(start + a1 + 1, P.N))   # price bars held (open k -> open k+1)
                lo_, hi_, op_ = P.lo[a, k], P.hi[a, k], P.op[a, k]
                if sgn > 0:
                    stop, tgt = entry * (1 - ks * at), entry * (1 + kt * at)
                    hs = (lo_ <= stop) if ks else np.zeros(len(k), bool)
                    ht = (hi_ >= tgt) if kt else np.zeros(len(k), bool)
                else:
                    stop, tgt = entry * (1 + ks * at), entry * (1 - kt * at)
                    hs = (hi_ >= stop) if ks else np.zeros(len(k), bool)
                    ht = (lo_ <= tgt) if kt else np.zeros(len(k), bool)
                hit = hs | ht
                if not hit.any():
                    continue
                f = int(np.argmax(hit))
                px = stop if hs[f] else tgt                       # both in one bar: the stop (cautious)
                if (sgn > 0 and hs[f] and op_[f] < stop) or (sgn < 0 and hs[f] and op_[f] > stop):
                    px = op_[f]                                    # gapped through the stop: out at the open
                i = a0 + f
                g[a, i] = px / max(op_[f], 1e-12) - 1              # this bar ends at the exit price
                W[a, i + 1:a1] = 0
    if cfg.get("exit_plan", "single") != "single":                # signal-group exits on long positions
        _exit_ladder(P, W, g, dec, start, n, cfg)
    gross_ret = (W * g).sum(0)
    dW = np.abs(np.diff(np.concatenate([np.zeros((A, 1)), W], 1), axis=1))
    if cfg.get("fees") == "maker" and P.market not in EQUITY:      # limit orders at the next open: filled only if
        for j, t in enumerate(dec):                               # the bar trades through the limit, else taker
            a0 = t - start
            if t + 1 >= P.N:
                continue
            buy, sell = dW[:, a0] > 0, dW[:, a0] > 0
            up = W[:, a0] > (W[:, a0 - 1] if a0 else 0)
            filled = np.where(up, P.lo[:, t + 1] < P.op[:, t + 1] * (1 - 1e-4), P.hi[:, t + 1] > P.op[:, t + 1] * (1 + 1e-4))
            rate_m[:, a0] = np.where(filled, 0.00075, 0.0012)
    if cfg["model"] == "overnight":                               # close -> next open, two trades a day
        P.extras()
        og = np.zeros((A, n))
        nx = np.minimum(np.arange(start, end) + 1, P.N - 1)
        og[:] = P.op[:, nx] / np.maximum(P.cl[:, start:end], 1e-12) - 1
        gross_ret = (W * og).sum(0)
        dW = 2 * np.abs(W)
    dw = dW.sum(0)
    fund = (W * P.fund[:, start:end]).sum(0) if cfg["direction"] != "long" else np.zeros(n)
    base = gross_ret - (rate_m * dW).sum(0) - fund
    cost_avg = float(rate.mean())
    # risk rules, bar by bar: 5% daily loss stop (flat until the next day), 20% drawdown kill switch
    days = P.time[start:end].normalize().asi8
    ret = np.zeros(n); eq, peak, day0, d_eq, flat_day, kills, until = 1.0, 1.0, None, 1.0, None, [], -1
    gross = np.abs(W).sum(0)
    cool = int(RISK["cooldown_days"] * P.bpy / 365.25)
    for i in range(n):
        if i < until:
            continue
        if i == until:
            ret[i] -= cost_avg * gross[i]                         # back in after the cool-down, from a fresh peak
            peak = eq * (1 + ret[i])
        d = days[i]
        if d != day0:
            day0, d_eq = d, eq
            if flat_day is not None and flat_day != d:
                ret[i] -= cost_avg * gross[i]                     # buy back in
                flat_day = None
        if flat_day is not None:
            continue
        r = base[i]
        ret[i] += r
        eq *= 1 + ret[i]
        peak = max(peak, eq)
        if eq < peak * (1 - RISK["kill_dd"]):
            kills.append(i); until = i + 1 + cool
            eq *= 1 - cost_avg * gross[i]
            ret[i] = (1 + ret[i]) * (1 - cost_avg * gross[i]) - 1
        elif eq < d_eq * (1 - RISK["day_loss"]):
            flat_day = d
            eq *= 1 - cost_avg * gross[i]
            ret[i] = (1 + ret[i]) * (1 - cost_avg * gross[i]) - 1
    return {"ret": ret, "gross": gross, "turnover": dw, "kills": kills, "eq": np.cumprod(1 + ret), "wd": wd, "dec": dec,
            "bear": None if bear is None else bear[dec]}


def metrics(P, ret, bt=None, pred=None, H=None, start=None, end=None):
    years = len(ret) / P.bpy
    eq = np.cumprod(1 + ret)
    dd = 1 - eq / np.maximum.accumulate(eq)
    sd = ret.std()
    down = ret[ret < 0].std() if (ret < 0).any() else 0
    m = {"sharpe": float(ret.mean() / sd * math.sqrt(P.bpy)) if sd > 0 else 0.0,
         "sortino": float(ret.mean() / down * math.sqrt(P.bpy)) if down > 0 else 0.0,
         "total": float(eq[-1] - 1), "cagr": float(eq[-1] ** (1 / max(years, 1e-9)) - 1) if eq[-1] > 0 else -1.0,
         "maxdd": float(dd.max()), "years": float(years)}
    if bt is not None:
        m.update(turnover=float(bt["turnover"].sum() / max(years, 1e-9)), exposure=float(bt["gross"].mean()),
                 kills=len(bt["kills"]))
    if pred is not None:
        y, _, known = P.targets(H)
        t = pred["t"]
        kn = known[:, t]
        mu, yy = pred["mu"][kn], y[:, t][kn]
        m["ic"] = float(np.corrcoef(mu, yy)[0, 1]) if len(mu) > 10 and mu.std() > 0 else 0.0
        m["hit"] = float(np.mean(np.sign(mu) == np.sign(yy))) if len(mu) else 0.5
    return m


def benchmark(P, start, end, H=None):
    """Equal-weight buy-and-hold of every tradable asset (monthly-ish rebalance ignored), after one entry cost."""
    W = P.ok[:, start:end].astype(float)
    W = W / np.maximum(W.sum(0), 1)
    ret = (W * P.g[:, start:end]).sum(0)
    ret[0] -= P.cost
    return ret


def evaluate(cfg, market, tf, which="val", verbose=False, keep_returns=False):
    """Walk-forward judgement of one configuration: per-fold metrics and their summary.
    which: "val" (the 4 validation folds), "lockbox", or a regime name (covid / luna / ftx)."""
    P = panel(market, tf)
    cfg = config(**cfg)
    if cfg["H"] is None:
        cfg["H"] = P.H
    folds = {"val": [f for f in P.folds() if f[0] != "lockbox"],
             "lockbox": [f for f in P.folds() if f[0] == "lockbox"]}.get(which) or [P.regime(which)]
    res, rets, brets = [], [], []
    for fold in folds:
        pred = predictions(P, cfg, fold, verbose=verbose)
        bt = backtest(P, pred, cfg, fold[2], fold[3], train_end=fold[1])
        m = metrics(P, bt["ret"], bt, pred, cfg["H"], fold[2], fold[3])
        b = benchmark(P, fold[2], fold[3])
        bm = metrics(P, b)
        m.update(fold=fold[0], start=P.label(fold[2]), end=P.label(fold[3]), bench_sharpe=bm["sharpe"],
                 bench_total=bm["total"], bench_maxdd=bm["maxdd"], macs=int(pred["macs"]), synops=int(pred["synops"]))
        res.append(m); rets.append(bt["ret"]); brets.append(b)
        if verbose:
            print(f"  {fold[0]:8s} {m['start'][:10]} -> {m['end'][:10]}  sharpe {m['sharpe']:+.2f} (bench {bm['sharpe']:+.2f})  "
                  f"total {m['total']:+.1%}  maxdd {m['maxdd']:.1%}  ic {m['ic']:+.3f}  turnover {m['turnover']:.0f}/y", flush=True)
    allr = np.concatenate(rets)
    allm = metrics(P, allr)
    out = {"cfg": cfg, "folds": res,
           "sharpe": float(np.mean([r["sharpe"] for r in res])), "sharpe_min": float(min(r["sharpe"] for r in res)),
           "sharpe_all": allm["sharpe"], "total": float(np.prod([1 + r["total"] for r in res]) - 1),
           "maxdd": float(max(r["maxdd"] for r in res)), "ic": float(np.mean([r["ic"] for r in res])),
           "hit": float(np.mean([r["hit"] for r in res])), "turnover": float(np.mean([r["turnover"] for r in res])),
           "beats_bench": int(sum(r["sharpe"] > r["bench_sharpe"] for r in res)),
           "bench_sharpe": float(np.mean([r["bench_sharpe"] for r in res])),
           "kills": int(sum(r["kills"] for r in res)),
           "macs": res[0]["macs"], "synops": res[0]["synops"],
           "energy_uj": float((res[0]["macs"] * C.E_MAC_PJ + res[0]["synops"] * C.E_AC_PJ) * 1e-6),
           "n_bars": int(len(allr))}
    if keep_returns:
        out["returns"], out["bench_returns"] = allr, np.concatenate(brets)
    return out


# ---- statistics: how much of the best Sharpe is luck? ------------------------------------------------------
def deflated_sharpe(ret, n_trials, var_trial_sr, bpy):
    """Deflated Sharpe ratio (Bailey & Lopez de Prado 2014): the probability that the true Sharpe is above what the
    best of n_trials random strategies would show by luck. ret: per-bar returns of the chosen strategy;
    var_trial_sr: variance of the (annualised) Sharpe ratios of all trials."""
    from scipy.stats import kurtosis, norm, skew
    n = len(ret)
    if ret.std() == 0:                                                     # never traded: nothing to test
        return 0.0, 0.0
    sr = ret.mean() / ret.std()                                            # per bar
    g3, g4 = skew(ret), kurtosis(ret, fisher=False)
    v = max(var_trial_sr, 1e-12) / bpy                                     # per-bar variance of the trial Sharpes
    e = 0.5772156649
    N = max(n_trials, 2)
    sr0 = math.sqrt(v) * ((1 - e) * norm.ppf(1 - 1 / N) + e * norm.ppf(1 - 1 / (N * math.e)))
    z = (sr - sr0) * math.sqrt(n - 1) / math.sqrt(max(1 - g3 * sr + (g4 - 1) / 4 * sr ** 2, 1e-12))
    return float(norm.cdf(z)), float(sr0 * math.sqrt(bpy))


# ---- the latest signal (paper trading and the app) ------------------------------------------------------
def goal():
    return json.loads((HERE / "goal.json").read_text())


def strategy(market=None, tf=None):
    s = json.loads((HERE / "strategy.json").read_text())
    if market and tf:
        return s.get(f"{market}_{tf}", s.get("default"))
    return s


_live = {}


def live_predict(cfg, market, tf, arr):
    """Predictions (mu, lv) for the LAST bar of a live window `arr` (from arrays()), by a model trained on the whole
    frozen panel (every target known before END). Fitted models are kept in memory between calls."""
    P = panel(market, tf)
    cfg = config(**cfg)
    if cfg["H"] is None:
        cfg["H"] = P.H
    if int(cfg.get("seeds", 1)) > 1:
        ps = [live_predict(dict(cfg, seed=cfg["seed"] + i, seeds=1), market, tf, arr) for i in range(int(cfg["seeds"]))]
        return np.mean([p[0] for p in ps], 0), np.mean([p[1] for p in ps], 0)
    kind, T, H = cfg["model"], cfg["T"], cfg["H"]
    fi = [FEATS.index(f) for f in GROUPS[cfg["feats"]]]
    X = arr["X"]
    A, n = X.shape[0], X.shape[1]
    last = X[:, -1]
    a_all, t_all = np.arange(A), np.full(A, n - 1)
    Xf = np.ascontiguousarray(X[:, :, fi])
    if cfg.get("encode") == "delta" and kind in ("lif", "lsm"):
        Xf = np.minimum(_turbofan_encode()(X[:, :, fi], "delta", delta=0.5, alpha=0.5)[0], 8).astype(np.float32)
    key = (market, tf, json.dumps(_mkey(cfg), default=str))
    if kind == "overnight":
        mu = np.full(A, -9.0)
        for a_ in ("SPY", "QQQ"):
            if a_ in [str(v) for v in arr["assets"]]:
                mu[[str(v) for v in arr["assets"]].index(a_)] = 1.0
        return mu, np.zeros(A)
    if kind == "ctrend":
        if A < 5:
            return np.zeros(A), np.zeros(A)
        dates, known_at, B, ok = ctrend_betas(P, H)
        beta = (B * ok[:, None]).sum(0) / max(ok.sum(), 1)
        m = arr["fv"][:, -1]
        Z = _csz(arr["CT"][:, -1].astype(np.float64), m)
        return np.where(m, Z @ beta[:-1] + beta[-1], 0.0), np.zeros(A)
    if kind == "ens":
        mus, lvs = [], []
        lock = [f for f in P.folds() if f[0] == "lockbox"][0]
        for mname in [x for x in str(cfg["members"]).split("+") if x]:
            mc = dict(cfg, model=mname, members="", encode="raw")
            ref = predictions(P, config(**mc), lock)["mu"]
            rms = float(np.sqrt(np.mean(ref.astype(np.float64) ** 2))) or 1.0
            m_, l_ = live_predict(mc, market, tf, arr)
            mus.append(np.asarray(m_) / rms); lvs.append(np.asarray(l_))
        return np.mean(mus, 0), np.mean(lvs, 0)
    if kind == "vmom":
        return last[:, FEATS.index("r64")] * 0.1, np.zeros(A)
    if kind == "buyhold":
        return np.ones(A), np.zeros(A)
    if kind == "random":
        return np.random.default_rng().standard_normal(A), np.zeros(A)
    if kind in ("momentum", "meanrev", "trend", "rsi_pullback"):
        fx = lambda f: last[:, FEATS.index(f)]
        mu = {"momentum": fx("r64") * 0.1, "meanrev": -fx("r4") * 0.1, "trend": fx("trend") * 0.2,
              "rsi_pullback": np.where(fx("trend") > 0, np.maximum(-fx("rsi") - 0.5, 0), 0.0)}[kind]
        return mu, np.zeros(A)
    y, yv, known = P.targets(H, cfg["target"])
    if kind in FIT_KINDS:
        if key not in _live:
            Pf = P.X[:, :, fi]
            a, t = _sample(P, known, 0, P.N, T, cap=400_000, seed=cfg["seed"], H=H)
            Z = _tab(Pf, a, t, T)
            if kind == "ridge":
                _live[key] = ("ridge", _ridge(Z.astype(np.float64), np.stack([y[a, t], yv[a, t]], 1).astype(np.float64)))
            else:
                from sklearn.ensemble import HistGradientBoostingRegressor as HGB
                k = np.random.default_rng(0).choice(len(a), min(len(a), 250_000), replace=False)
                _live[key] = ("gbm", [HGB(max_iter=300, learning_rate=0.05, max_leaf_nodes=31, min_samples_leaf=200,
                                          early_stopping=True, random_state=cfg["seed"]).fit(Z[k], tg)
                                      for tg in (y[a[k], t[k]], yv[a[k], t[k]])])
        typ, m = _live[key]
        Zd = _tab(Xf, a_all, t_all, T)
        p = _ridge_pred(m, Zd) if typ == "ridge" else np.stack([mm.predict(Zd) for mm in m], 1)
        return p[:, 0], p[:, 1]
    if kind in RES_KINDS:
        if key not in _live:
            res = Reservoir(kind, Xf.shape[2], seed=cfg["seed"])
            stride = 1 if P.N < 200_000 else max(1, H)
            keep = np.arange(0, P.N, stride)
            Sx = res.states(_inputs(P, cfg), keep)
            pos = {int(v): i for i, v in enumerate(keep)}
            a, t = _sample(P, known, 0, P.N, 1, H=H)
            on = np.isin(t, keep); a, t = a[on], t[on]
            if len(a) > 400_000:
                k = np.sort(np.random.default_rng(0).choice(len(a), 400_000, replace=False)); a, t = a[k], t[k]
            Pin = _inputs(P, cfg)
            Z = np.concatenate([Sx[[pos[int(v)] for v in t], a], Pin[a, t]], 1)
            _live[key] = (res, _ridge(Z.astype(np.float64), np.stack([y[a, t], yv[a, t]], 1).astype(np.float64), lam=3.0))
        res, w = _live[key]
        st = res.states(Xf, np.array([n - 1]))[0]                    # the reservoir warms up on the live window
        p = _ridge_pred(w, np.concatenate([st, Xf[:, -1]], 1))
        return p[:, 0], p[:, 1]
    if key not in _live:
        _live[key] = train_nn(P, cfg, P.N)[0]
    p = _nn_predict(_live[key], Xf, a_all, t_all, T)
    return p[:, 0], p[:, 1]
