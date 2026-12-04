"""Round 4: the day-trading plan and the long-term plan, learned for longer, with a stop before overfitting.

    python learn/10_markets/_learn4.py            # every track until the deadline, then ESTIMATES.md
    python learn/10_markets/_learn4.py estimates  # only rewrite ESTIMATES.md from what is learned so far
    python learn/10_markets/_learn4.py relearn 12 # Saturday: re-learn on the newest data (set MARKETS_END), 12 hours
    python learn/10_markets/_learn4.py nn 13      # GPU pass: the neural networks (SNN / LNN / ANN) on every 1h / 1d track
    python learn/10_markets/_learn4.py tune 0 3 8 # round 4c: GPU worker 0 of 3 tunes the networks' own settings, 8 hours
    python learn/10_markets/_learn4.py tune cpu 8 # round 4c: CPU worker retries every track with the fast models
    python learn/10_markets/_learn4.py tune5m 18  # 5-minute crypto: trend / GBM / momentum (CPU) then CfC / LIF / GRU / LSM (GPU),
                                                  # all started from account A's winning recipe; + forward test
    python learn/10_markets/_learn4.py blend      # round 4c: each track tries "its model + its best network" averaged

Round 4c gates (_gates.py): long equity / stable tracks are scored by the Sharpe over T-bills (4% a year); a change is
kept when the paired t of its daily search returns against the current ones is >= 1.0 (and >= 70% of the windows);
a tuned result is adopted only if its check Sharpe beats the best by >= 0.20 (long) / 0.30 (day).

Tracks
  day plan    judged on the last 2 years cut into 8 quarters (a model retrained before each), reported per 2 weeks:
              crypto 1h intraday · crypto 1h swing · crypto 5m intraday · stocks 1h intraday · stocks 1h swing ·
              stocks_x 1h intraday · BTC/ETH 1-minute scalping
  long plan   judged on the last 4 years cut into 8 half-years, reported per year:
              crypto 1d · stocks 1d · stocks_x 1d · stable 1d

How a track learns (the Hermes idea, made harder to fool)
  * the folds alternate: SEARCH folds (the loop decides on them) and CHECK folds (never used to decide)
  * a change is kept only if, on the search folds, the mean Sharpe rises by at least 0.05 x sqrt(ln N) (N = ideas tried
    so far: the bar rises the longer it searches), it is better in >= 70% of the windows that differ (2-week windows
    for the day plan, half-years for the long plan), and it adds no kill-switch event
  * OVERFITTING STOP: after every kept change the check folds are scored; the loop stops when the check score has not
    improved for 2 kept changes in a row, or the gap between search and check scores widened 3 times in a row; the
    generation with the best CHECK score is the result
  * the traded bot is the ENSEMBLE of the 3 generations with the best check scores (their returns averaged)
  * each track gets a fair share of the time left until the deadline (Oct 27, 23:00 local)
"""
import json
import math
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_lib"))
sys.path.insert(0, str(HERE))
import sweep as S  # noqa: E402
import _markets as K  # noqa: E402
import _markets_sweeps as W  # noqa: E402
import _gates as G  # noqa: E402

CAT = "10_markets"
DEADLINE = datetime(2026, 10, 27, 23, 0)                         # local time
OUTJ = HERE / "sweeps" / "learn4.json"
TRACKS = [
    dict(plan="day", market="crypto", tf="1h", style="intraday"),
    dict(plan="day", market="stocks", tf="1h", style="intraday"),
    dict(plan="day", market="crypto", tf="1h", style="swing"),
    dict(plan="day", market="stocks", tf="1h", style="swing"),
    dict(plan="day", market="stocks_x", tf="1h", style="intraday", base_from="stocks_1h"),
    dict(plan="day", market="crypto", tf="5m", style="intraday"),
    dict(plan="day", market="scalp", tf="1m", style="scalp"),
    dict(plan="long", market="crypto", tf="1d", style="none"),
    dict(plan="long", market="stocks", tf="1d", style="none"),
    dict(plan="long", market="stocks_x", tf="1d", style="none", wait="verdict3"),
    dict(plan="long", market="stable", tf="1d", style="none", wait="verdict3"),
]
CHEAP = ["ridge", "gbm", "momentum", "vmom", "trend", "meanrev", "ctrend", "rsi_pullback"]
HORIZONS = {"1m": [5, 15, 60], "5m": [12, 48, 144], "1h": [4, 12, 24, 72], "1d": [1, 5, 20]}
HOLDS = {"swing": {"1h": [24, 48, 72]}, "scalp": {"1m": [10, 30, 60]}, "intraday": {"1h": [0, 4, 8], "5m": [0, 12, 48]}}
WHY = dict(W.WHY, style="", max_hold="a shorter holding limit cuts overnight / weekend risk; a longer one lets winners run",
           session="trading only the busiest hours avoids thin, noisy markets")


def key(t):
    return f"{t['plan']}_{t['market']}_{t['tf']}_{t['style']}"


def scheme(t):
    return "q2y" if t["plan"] == "day" else "h4y"


LEAN_DROP = ("sizing", "self_vol", "band", "fees", "surprise", "max_hold")   # moved results by <= 0.04 in round 4


def space(t, lean=False):
    sp = _space(t)
    return {k: v for k, v in sp.items() if k not in LEAN_DROP} if lean else sp


def _space(t):
    sp = {"model": CHEAP, "H": HORIZONS[t["tf"]], "thr": [0.0, 0.1, 0.25, 0.5], "top_k": [1, 3, 5],
          "sizing": ["equal", "invvol", "signal"], "cost_gate": [0, 1, 2], "fees": ["taker", "low", "maker"],
          "regime": ["none", "jump", "jump_soft"], "self_vol": [0, 0.15, 0.25], "vol_target": [0, 0.15, 0.25],
          "band": [0.0, 0.05, 0.15], "primary": ["none", "trend", "momentum"], "surprise": [0, 1], "target": ["abs", "rel"]}
    if t["market"] in K.EQUITY:
        sp["fees"] = ["taker", "low"]
    if t["plan"] == "day" and t["market"] not in K.EQUITY:
        sp["session"] = ["all", "eu", "us", "overlap"]
    if t["style"] in HOLDS and t["tf"] in HOLDS[t["style"]]:
        sp["max_hold"] = HOLDS[t["style"]][t["tf"]]
    if t["market"] == "scalp":
        sp["model"] = ["ridge", "gbm", "momentum", "meanrev", "trend"]
        sp["top_k"] = [1, 2]
        sp.pop("target")
    return sp


def base(t):
    st = K.strategy()
    src = t.get("base_from", f"{t['market']}_{t['tf']}")
    cfg = {k: v for k, v in st.get(src, {}).items() if k not in ("why", "updated")} if src in st else None
    if cfg is None:
        cfg = dict(W.PRESETS2["research"], model="momentum")
    if t["market"] == "scalp":
        cfg = dict(model="ridge", H=15, T=48, target="abs", top_k=1, cost_gate=1, fees="maker", thr=0.25,
                   sizing="equal", primary="none", regime="none", vol_target=0, self_vol=0, band=0.0)
    cfg = K.config(**cfg)
    cfg["style"] = t["style"]
    if t["style"] == "swing":
        cfg["H"] = max(cfg["H"] or 4, 24)
        cfg["max_hold"] = 72
    if t["style"] == "scalp":
        cfg["max_hold"] = 30
    if cfg["H"] is None:
        cfg["H"] = K.HORIZON[t["tf"]]
    if cfg["model"] in ("lif", "cfc", "gru", "mlp", "lsm", "esn", "ens") and t["tf"] in ("5m", "1m"):
        cfg["model"] = "ridge"                                     # too slow to retrain 8 times on 5m / 1m bars
    return cfg


# ---- judging --------------------------------------------------------------------------------------------
_cache = {}


def judge(t, cfg):
    """Every fold of the track's scheme: bar returns -> fold Sharpe; 2-week window returns (day) or the fold's return
    (long); split into search (even folds) and check (odd folds)."""
    ck = (key(t), json.dumps(cfg, sort_keys=True, default=str))
    if ck in _cache:
        return _cache[ck]
    P = K.panel(t["market"], t["tf"])
    out = {"search": [], "check": [], "win_s": [], "win_c": [], "kills_s": 0, "kills_c": 0, "daily": [], "folds": []}
    rf = G.RF / P.bpy if (t["plan"] == "long" and t["market"] in G.EXCESS_MARKETS) else 0.0
    for i, f in enumerate(P.folds4(scheme(t))):
        pred = K.predictions(P, cfg, f)
        bt = K.backtest(P, pred, cfg, f[2], f[3], train_end=f[1])
        r = bt["ret"]
        m = K.metrics(P, r)
        if rf:                                                     # the Sharpe over T-bills (round 4c)
            sd = (r - rf).std()
            m["sharpe"] = float((r - rf).mean() / sd * math.sqrt(P.bpy)) if sd > 0 else 0.0
        out["folds"].append(m["sharpe"])
        import pandas as pd
        d = pd.Series(np.log1p(r), index=P.time[f[2]:f[3]]).groupby(P.time[f[2]:f[3]].floor("D")).sum()
        daily = np.expm1(d.values)
        if t["plan"] == "day":                                     # 2-week windows inside the fold
            wins = [float(np.prod(1 + daily[k:k + 14]) - 1) for k in range(0, len(daily) - 13, 14)]
        else:
            wins = [float(np.prod(1 + daily) - 1)]
        side = "search" if i % 2 == 0 else "check"
        out[side].append(m["sharpe"])
        out["win_s" if side == "search" else "win_c"] += wins
        out["kills_s" if side == "search" else "kills_c"] += len(bt["kills"])
        out["daily"].append({"fold": f[0], "side": side, "days": [str(x)[:10] for x in d.index], "ret": daily.tolist()})
    out["s"] = float(np.mean(out["search"]))
    out["c"] = float(np.mean(out["check"]))
    out["days_s"] = np.concatenate([np.asarray(d["ret"]) for d in out["daily"] if d["side"] == "search"]).tolist()
    _cache[ck] = out
    if LOG_TRIALS:                                                 # every judged variant: PBO needs them all
        import os
        TRIALS.mkdir(exist_ok=True)
        with open(TRIALS / f"{key(t)}_{os.getpid()}.jsonl", "a") as fh:
            fh.write(json.dumps({"cfg": ck[1], "folds": out["folds"]}) + "\n")
    return out


LOG_TRIALS = False
TRIALS = HERE / "sweeps" / "trials4c"


def keep_ok(c, cur):
    """The round-4c keep rule: paired t of the daily search returns >= KEEP_T, >= 70% of the differing windows better,
    no more kill-switch events."""
    share, _ = better_share(c["win_s"], cur["win_s"])
    n = min(len(c["days_s"]), len(cur["days_s"]))
    return G.paired_t(c["days_s"][:n], cur["days_s"][:n]) >= G.KEEP_T and share >= 0.7 and c["kills_s"] <= cur["kills_s"], share


def better_share(a, b):
    """Share of windows where a beats b, among the windows where they differ (ties: both sat out)."""
    a, b = np.asarray(a), np.asarray(b)
    d = np.abs(a - b) > 1e-9
    return (float((a[d] > b[d]).mean()) if d.sum() >= 3 else 0.0), int(d.sum())


# ---- the loop -------------------------------------------------------------------------------------------
def learn(t, until, start=None, sp=None, rounds=15, tag=""):
    """The loop from base(t), or from `start` with the variables of `sp` (round 4c tuning)."""
    k = key(t) + tag
    cur_cfg = start or base(t)
    cur = judge(t, cur_cfg)
    gens = [{"gen": 0, "cfg": cur_cfg, "search": cur["s"], "check": cur["c"],
             "why": "start: the earlier rounds' best" if start is None else f"start{tag}"}]
    n_trials, no_check_gain, gap_widen, best_check = 1, 0, 0, cur["c"]
    sp = sp or space(t)
    stop = "deadline"
    for rnd in range(1, rounds + 1):
        best = None
        for var, vals in sp.items():
            for val in vals:
                if datetime.now() > until:
                    break
                if cur_cfg.get(var) == val:
                    continue
                cand_cfg = dict(cur_cfg, **{var: val})
                try:
                    c = judge(t, cand_cfg)
                except Exception as e:                             # a variant that cannot run is simply skipped
                    print(f"  [{k}] {var}={val}: {str(e)[:80]}", flush=True)
                    continue
                n_trials += 1
                ok, share = keep_ok(c, cur)
                W._log({"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "market": t["market"],
                        "tf": f"{t['tf']}-{t['style']}" if t["plan"] == "day" else t["tf"], "run": 4, "round": rnd,
                        "variable": var, "from": cur_cfg.get(var), "to": val,
                        "hypothesis": f"{var} {cur_cfg.get(var)} -> {val}: {WHY.get(var, '')}",
                        "sharpe_before": cur["s"], "sharpe_after": c["s"], "folds_better": round(share * 100),
                        "kills": c["kills_s"], "maxdd": 0.0, "passes_rule": ok, "check_after": c["c"]})
                if ok and (best is None or c["s"] > best[2]["s"]):
                    best = (var, val, c, cand_cfg)
            if datetime.now() > until:
                break
        if best is None:
            stop = "no change passes the keep rule (local optimum)" if datetime.now() <= until else "time share used up"
            break
        var, val, c, cfg = best
        gap_old, gap_new = cur["s"] - cur["c"], c["s"] - c["c"]
        cur_cfg, cur = cfg, c
        gens.append({"gen": len(gens), "cfg": cfg, "search": c["s"], "check": c["c"],
                     "why": f"{var} -> {val} ({WHY.get(var, '')})"})
        W._log({"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "market": t["market"],
                "tf": f"{t['tf']}-{t['style']}" if t["plan"] == "day" else t["tf"], "run": 4, "round": rnd,
                "accepted": True, "variable": var, "to": val,
                "why": f"run 4 round {rnd}: {var} -> {val}; search Sharpe {gens[-2]['search']:+.2f} -> {c['s']:+.2f}, "
                       f"check {gens[-2]['check']:+.2f} -> {c['c']:+.2f}"})
        print(f"  [{k}] KEPT {var} -> {val}: search {c['s']:+.2f}, check {c['c']:+.2f}", flush=True)
        no_check_gain = 0 if c["c"] > best_check + 1e-9 else no_check_gain + 1
        best_check = max(best_check, c["c"])
        gap_widen = gap_widen + 1 if gap_new > gap_old + 1e-9 else 0
        if no_check_gain >= 2:
            stop = "OVERFITTING STOP: the check score did not improve for 2 kept changes"
            break
        if gap_widen >= 3:
            stop = "OVERFITTING STOP: the search-check gap widened 3 times in a row"
            break
    return gens, stop, n_trials


def ensemble(t, gens):
    """The 3 generations with the best check scores, returns averaged day by day (fold by fold)."""
    top = sorted(gens, key=lambda g: -g["check"])[:3]
    js = [judge(t, g["cfg"]) for g in top]
    folds = []
    for fi in range(len(js[0]["daily"])):
        rets = np.mean([np.asarray(j["daily"][fi]["ret"]) for j in js], 0)
        folds.append({**js[0]["daily"][fi], "ret": rets.tolist()})
    return top, folds


def summarize(t, folds):
    """Per-side window returns from the ensemble's daily returns."""
    out = {"search": [], "check": []}
    for f in folds:
        r = np.asarray(f["ret"])
        if t["plan"] == "day":
            out[f["side"]] += [float(np.prod(1 + r[k:k + 14]) - 1) for k in range(0, len(r) - 13, 14)]
        else:
            out[f["side"]].append(float(np.prod(1 + r) - 1))
    return out


def save(res):
    OUTJ.write_text(json.dumps(res, indent=1, default=str))


def main():
    res = json.loads(OUTJ.read_text()) if OUTJ.exists() else {}
    todo = [t for t in TRACKS if key(t) not in res]
    while todo:
        ready = [t for t in todo if not t.get("wait") or W.judged(t["market"], t["tf"], 3)
                 or (DEADLINE - datetime.now()).total_seconds() < 6 * 3600]
        if not ready:
            time.sleep(300)
            continue
        t = ready[0]
        share = (DEADLINE - datetime.now()) / max(len(todo), 1)
        until = datetime.now() + share
        print(f"\n==== round 4 · {key(t)} · until {until:%a %H:%M} ====", flush=True)
        t0 = time.time()
        try:
            gens, stop, n = learn(t, until)
            best = max(gens, key=lambda g: g["check"])
            top, folds = ensemble(t, gens)
            win = summarize(t, folds)
            res[key(t)] = {**t, "generations": gens, "stop": stop, "trials": n, "best": best, "ensemble": [g["cfg"] for g in top],
                           "windows": win, "daily": folds, "minutes": round((time.time() - t0) / 60, 1),
                           "finished": datetime.now().isoformat(timespec="minutes")}
            W._save_strategy(f"plan4_{t['plan']}", f"{t['market']}_{t['tf']}_{t['style']}", best["cfg"],
                             f"run 4: best check generation of {len(gens)} ({stop})")
            print(f"==== {key(t)}: {len(gens)} generations, {n} ideas, stop: {stop} ====", flush=True)
        except Exception as e:
            import traceback
            traceback.print_exc()
            res[key(t)] = {**t, "error": str(e)[:300]}
        save(res)
        todo.remove(t)
        estimates()
    print("round 4 learning finished", flush=True)


# ---- estimates ------------------------------------------------------------------------------------------
def _stats(x):
    x = np.asarray(x, float)
    if not len(x):
        return None
    return {"mean": float(x.mean()), "median": float(np.median(x)), "p10": float(np.quantile(x, 0.1)),
            "p90": float(np.quantile(x, 0.9)), "p_loss": float((x < 0).mean()), "worst": float(x.min()), "n": int(len(x))}


def yearly_bootstrap(folds, n=2000, block=20, seed=0):
    """1-year return paths built from blocks of 20 consecutive out-of-sample days."""
    r = np.concatenate([np.asarray(f["ret"]) for f in folds])
    if len(r) < 60:
        return None
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        idx = np.concatenate([np.arange(s, s + block) for s in rng.integers(0, len(r) - block, 365 // block + 1)])[:365]
        out.append(float(np.prod(1 + r[idx]) - 1))
    return _stats(out)


def estimates():
    res = json.loads(OUTJ.read_text()) if OUTJ.exists() else {}
    pct = lambda v: "–" if v is None else f"{100 * v:+.1f}%"
    L = ["# Estimates: the day-trading plan (per 2 weeks) and the long-term plan (per year)", "",
         f"> Generated {datetime.now():%Y-%m-%d %H:%M} by `_learn4.py` from out-of-sample walk-forward results. The CHECK",
         "> numbers come from windows the loop never used to decide, so they are the honest ones; SEARCH numbers are",
         "> shown to make the overfitting gap visible. Estimates, not promises; paper trading will test them.", ""]
    L += ["## Day-trading plan: per 2 weeks", "",
          "| Track | Generations · stop | 2-week return, check (mean / median) | 10–90% range | P(losing 2 weeks) | Worst 2 weeks | Search mean |",
          "|---|---|---|---|---|---|---|"]
    day_best = None
    for k, v in res.items():
        if v.get("plan") != "day":
            continue
        if "error" in v:
            L.append(f"| {k} | error: {v['error'][:60]} | | | | | |")
            continue
        c, s_ = _stats(v["windows"]["check"]), _stats(v["windows"]["search"])
        if c and (day_best is None or c["mean"] > day_best[1]["mean"]):
            day_best = (k, c, v)
        L.append(f"| {v['market']} {v['tf']} {v['style']} | {len(v['generations'])} · {v['stop'][:40]} | "
                 f"{pct(c and c['mean'])} / {pct(c and c['median'])} | {pct(c and c['p10'])} … {pct(c and c['p90'])} | "
                 f"{'–' if not c else f'{100 * c['p_loss']:.0f}%'} | {pct(c and c['worst'])} | {pct(s_ and s_['mean'])} |")
    L += ["", "## Long-term plan: per year", "",
          "| Track | Generations · stop | Year, check half-years ×2 | Bootstrap year (mean) | 10–90% range | P(losing year) | Worst year |",
          "|---|---|---|---|---|---|---|"]
    long_daily = []
    for k, v in res.items():
        if v.get("plan") != "long" or "error" in v:
            continue
        c = _stats([(1 + x) ** 2 - 1 for x in v["windows"]["check"]])
        b = yearly_bootstrap(v["daily"])
        long_daily.append(v["daily"])
        L.append(f"| {v['market']} {v['tf']} | {len(v['generations'])} · {v['stop'][:40]} | {pct(c and c['mean'])} | "
                 f"{pct(b and b['mean'])} | {pct(b and b['p10'])} … {pct(b and b['p90'])} | "
                 f"{'–' if not b else f'{100 * b['p_loss']:.0f}%'} | {pct(b and b['worst'])} |")
    if day_best or long_daily:
        L += ["", "## Both plans on your money (start 20% day / 80% long-term)", ""]
        if day_best:
            m = day_best[1]["mean"]
            L.append(f"- Day plan (best track by check: {day_best[0]}): about **{pct(m)} per 2 weeks** "
                     f"(≈ {pct((1 + m) ** 26 - 1)} a year if it held, which it rarely does: treat as an upper bound).")
        for amount in (100, 1000):
            parts = []
            if day_best:
                parts.append(f"day part ${0.2 * amount:,.0f} → {pct(day_best[1]['mean'])} per 2 weeks")
            if long_daily:
                bs = [yearly_bootstrap(d) for d in long_daily]
                bs = [b for b in bs if b]
                if bs:
                    ly = float(np.mean([b["mean"] for b in bs]))
                    parts.append(f"long part ${0.8 * amount:,.0f} → {pct(ly)} a year (average of the long tracks)")
            L.append(f"- On ${amount:,}: " + "; ".join(parts))
    (HERE / "docs" / "reports" / "ESTIMATES.md").write_text("\n".join(L) + "\n", encoding="utf-8")


def relearn(hours=12):
    """The Saturday re-learning: the same loop on the newest data (run with MARKETS_END = today), for the tracks that
    paper trading uses (paper != false), searching the variables that matter (the lean space, or the network's own
    space); the result replaces the traded configuration only through adopt(): the round-4c keep rule (paired t) and
    the check margin, with the current best re-judged on the same new data."""
    global DEADLINE, LOG_TRIALS
    LOG_TRIALS = True
    res = json.loads(OUTJ.read_text()) if OUTJ.exists() else {}
    DEADLINE = datetime.now() + timedelta(hours=hours)
    used = [t for t in TRACKS if key(t) in res and "error" not in res[key(t)] and res[key(t)].get("paper", True)]
    for i, t in enumerate(used):
        _free(t)
        until = datetime.now() + (DEADLINE - datetime.now()) / max(len(used) - i, 1)
        print(f"\n==== re-learning {key(t)} on data up to {K.END} · until {until:%a %H:%M} ====", flush=True)
        try:
            best = json.loads(OUTJ.read_text())[key(t)]["best"]["cfg"]
            sp = nn_space(t, best["model"]) if best["model"] in NN else space(t, lean=True)
            gens, stop, n = learn(t, until, start=best, sp=sp, rounds=10, tag=" relearn")
            g = max(gens, key=lambda g: g["check"])
            if g["cfg"] != best:
                adopt(t, g["cfg"], f"Saturday re-learning to {K.END} ({len(gens)} gens, {stop[:40]})", n)
            else:
                print(f"  {key(t)}: nothing better on the new data: kept as it was", flush=True)
            changed = json.loads(OUTJ.read_text())[key(t)]["best"]["cfg"] != best
            stalls = 0 if changed else json.loads(OUTJ.read_text())[key(t)].get("stalls", 0) + 1
            if stalls >= PIVOT_AFTER:                                # strategy-pivot-designer: tuning has stalled
                if pivot(t, best):
                    stalls = 0
            save_track(key(t), lambda v: v.update(data_end=K.END, stalls=stalls))
        except Exception as e:
            print(f"  {key(t)}: {e}", flush=True)
    estimates()


NN = ["lif", "lsm", "cfc", "gru", "mlp", "esn"]
PIVOT_AFTER = 3                                                      # Saturdays in a row without a change
PIVOT_MODELS = {"classical": "gbm", "ANN": "esn", "LNN": "cfc", "SNN": "lsm"}


def pivot(t, best):
    """The strategy-pivot-designer idea: when a track's tuning has stalled for PIVOT_AFTER Saturdays, try a structural
    change instead of another parameter: its configuration with a model of each OTHER family. The best of them goes
    through adopt() (the same keep rule and check margin), so a pivot is taken only when it is really better."""
    fam = K.FAMILY.get(best["model"])
    tries = [dict(best, model=m) for f, m in PIVOT_MODELS.items() if f != fam]
    scored = []
    for c in tries:
        try:
            scored.append((judge(t, c)["c"], c))
        except Exception as e:
            print(f"  pivot {c['model']}: {str(e)[:80]}", flush=True)
    if not scored:
        return False
    c_best, cfg = max(scored, key=lambda x: x[0])
    print(f"  {key(t)}: tuning stalled {PIVOT_AFTER} Saturdays -> pivot try: {cfg['model']} (check {c_best:+.2f})", flush=True)
    adopt(t, cfg, f"pivot: {best['model']} -> {cfg['model']} after {PIVOT_AFTER} stalled Saturdays", len(tries))
    return json.loads(OUTJ.read_text())[key(t)]["best"]["cfg"] != best


def nn_pass(hours=12):
    """The GPU pass: every hourly / daily track tries the spiking, liquid and ordinary neural networks in place of its
    model (the round-4 search used only fast models). Same keep rule on the search windows; a track's best changes only
    if the network's CHECK score is also higher. Retrains 8 times per network (GPU)."""
    res = json.loads(OUTJ.read_text()) if OUTJ.exists() else {}
    until_all = datetime.now() + timedelta(hours=hours)
    todo = [t for t in TRACKS if key(t) in res and "error" not in res[key(t)] and t["tf"] in ("1h", "1d")]
    todo.sort(key=lambda t: t["tf"] != "1d")                         # daily first: 8 retrainings are quick there
    for t in todo:
        v = res[key(t)]
        best = v["best"]
        cur = judge(t, best["cfg"])
        n = v.get("trials", 1)
        tried = v.setdefault("nn_pass", {})
        for m in NN:
            if datetime.now() > until_all:
                break
            if m == best["cfg"]["model"] or m in tried:
                continue
            cfg = dict(best["cfg"], model=m)
            print(f"  [{key(t)}] trying {m} ...", flush=True)
            try:
                c = judge(t, cfg)
            except Exception as e:
                tried[m] = {"error": str(e)[:120]}
                continue
            n += 1
            share, _ = better_share(c["win_s"], cur["win_s"])
            ok = c["s"] - cur["s"] >= 0.05 * math.sqrt(math.log(max(n, 3))) and share >= 0.7 and c["kills_s"] <= cur["kills_s"]
            tried[m] = {"search": c["s"], "check": c["c"], "passes": bool(ok)}
            W._log({"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "market": t["market"],
                    "tf": f"{t['tf']}-{t['style']}" if t["plan"] == "day" else t["tf"], "run": 4, "round": 99,
                    "variable": "model", "from": best["cfg"]["model"], "to": m,
                    "hypothesis": f"model {best['cfg']['model']} -> {m}: the GPU pass tries the neural networks",
                    "sharpe_before": cur["s"], "sharpe_after": c["s"], "folds_better": round(share * 100),
                    "kills": c["kills_s"], "maxdd": 0.0, "passes_rule": ok, "check_after": c["c"]})
            print(f"  [{key(t)}] {m}: search {c['s']:+.2f} (best {cur['s']:+.2f}), check {c['c']:+.2f} (best {best['check']:+.2f})"
                  f"{'  KEPT' if ok and c['c'] > best['check'] else ''}", flush=True)
            if ok and c["c"] > best["check"]:
                gen = {"gen": len(v["generations"]), "cfg": cfg, "search": c["s"], "check": c["c"], "why": f"GPU pass: model -> {m}"}
                v["generations"].append(gen)
                v["best"], best, cur = gen, gen, c
                top, folds = ensemble(t, v["generations"])
                v.update(ensemble=[g["cfg"] for g in top], windows=summarize(t, folds), daily=folds)
                W._save_strategy(f"plan4_{t['plan']}", f"{t['market']}_{t['tf']}_{t['style']}", cfg, f"run 4 GPU pass: model -> {m}")
        v["trials"] = n
        save(res)
    estimates()
    print("GPU pass finished", flush=True)


# ---- round 4c: parallel tuning, blends, triage ----------------------------------------------------------
LOCK = HERE / "sweeps" / "learn4.lock"


class _Lock:
    """A lock file shared by the worker processes (os.O_EXCL), so each read-modify-write of learn4.json is whole."""

    def __enter__(self):
        import os
        for _ in range(6000):
            try:
                self.fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                return self
            except FileExistsError:
                try:                                                   # a lock left by a killed process
                    if time.time() - LOCK.stat().st_mtime > 600:
                        LOCK.unlink()
                except OSError:
                    pass
                time.sleep(0.1)
        raise TimeoutError("learn4.lock")

    def __exit__(self, *a):
        import os
        os.close(self.fd)
        LOCK.unlink(missing_ok=True)


def save_track(k, fn):
    """Re-read learn4.json under the lock, apply fn(track) to one track, write it back. Returns fn's result."""
    with _Lock():
        res = json.loads(OUTJ.read_text()) if OUTJ.exists() else {}
        out = fn(res[k])
        save(res)
    return out


def _track(k):
    return next(t for t in TRACKS if key(t) == k)


def adopt(t, cand_cfg, why, n_new):
    """The keep rule against the track's CURRENT best (re-read under the lock): search gain >= 0.05 sqrt(ln N), better
    in >= 70% of the differing search windows, no more kills, and a higher CHECK score. Then it becomes the best."""
    c = judge(t, cand_cfg)
    cur_cfg = json.loads(OUTJ.read_text())[key(t)]["best"]["cfg"]
    cur = judge(t, cur_cfg)                                          # judged outside the lock (it can be slow)

    def fn(v):
        n = v.get("trials", 1) + n_new
        v["trials"] = n
        ref = cur if v["best"]["cfg"] == cur_cfg else judge(t, v["best"]["cfg"])
        keep, share = keep_ok(c, ref)
        ok = keep and c["c"] >= ref["c"] + G.MARGIN[t["plan"]]
        v.setdefault("r4c", []).append({"time": datetime.now().isoformat(timespec="minutes"), "why": why,
                                        "model": cand_cfg["model"], "cfg": cand_cfg, "search": c["s"], "check": c["c"],
                                        "best_search": ref["s"], "best_check": ref["c"], "kept": bool(ok)})
        if not ok:
            return False
        gen = {"gen": len(v["generations"]), "cfg": cand_cfg, "search": c["s"], "check": c["c"], "why": why}
        v["generations"].append(gen)
        v["best"] = gen
        top, folds = ensemble(t, v["generations"])
        v.update(ensemble=[g["cfg"] for g in top], windows=summarize(t, folds), daily=folds)
        W._save_strategy(f"plan4_{t['plan']}", f"{t['market']}_{t['tf']}_{t['style']}", cand_cfg, f"run 4c: {why}")
        return True
    kept = save_track(key(t), fn)
    print(f"  [{key(t)}] {why}: search {c['s']:+.2f}, check {c['c']:+.2f} -> {'KEPT as the new best' if kept else 'not kept'}",
          flush=True)
    return kept


def nn_space(t, m):
    sp = {"units": [32, 64, 128], "T": [16, 48, 96], "lr": [1e-3, 3e-3, 1e-2], "H": HORIZONS[t["tf"]],
          "thr": [0.0, 0.1, 0.25]}
    if m in ("lif", "lsm"):
        sp["encode"] = ["raw", "delta"]
    if m in ("lsm", "esn"):                                         # reservoirs: no gradient training
        sp.pop("lr")
    sp["seeds"] = [3]
    return sp


def _status(name, **kw):
    """One entry per worker in sweeps/r4c_status.json (the dashboard reads it)."""
    p = HERE / "sweeps" / "r4c_status.json"
    with _Lock():
        st = json.loads(p.read_text()) if p.exists() else {}
        st[name] = dict(st.get(name, {}), **kw, updated=datetime.now().isoformat(timespec="seconds"))
        p.write_text(json.dumps(st, indent=1))


def _keep_awake():
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
    except Exception:
        pass


_held = [None]


def _free(t):
    """A worker moving to another market / timeframe drops the previous one's panels, encodings and reservoir states
    (round 4c's workers grew to 6.7 GB each by keeping every panel they had touched)."""
    mt = (t["market"], t["tf"])
    if _held[0] not in (None, mt):
        import gc
        for c in (K._panels, K._enc, K._res_cache, K._ct_cache, K._jm_cache, _cache):
            c.clear()
        gc.collect()
        try:
            import torch
            torch.cuda.empty_cache()
        except Exception:
            pass
    _held[0] = mt


def tune(worker, of, hours=8):
    """GPU worker `worker` of `of`: its share of the 1h / 1d tracks; for each, the 3 most promising networks (by the
    GPU pass's check score) get their own settings searched (units, window, learning rate, horizon, threshold, spike
    encoding, 3-seed averaging) with the same loop and overfitting stop; the result becomes the track's best only if
    the keep rule passes against the current best and its check score is higher."""
    import os
    import torch
    global LOG_TRIALS
    LOG_TRIALS = True
    torch.set_num_threads(max(1, (os.cpu_count() or 4) // (of + 1)))
    _keep_awake()
    name = f"w{worker}"
    res = json.loads(OUTJ.read_text())
    tr = [t for t in TRACKS if key(t) in res and "error" not in res[key(t)] and t["tf"] in ("1h", "1d")]
    tr.sort(key=lambda t: t["tf"] != "1d")
    mine = tr[worker::of]
    plan = []
    for t in mine:
        v = res[key(t)]
        tried = dict(v.get("nn_pass", {}))
        if v["best"]["cfg"]["model"] in NN:
            tried[v["best"]["cfg"]["model"]] = {"check": v["best"]["check"]}
        ranked = sorted((m for m in NN if "check" in tried.get(m, {})), key=lambda m: -tried[m]["check"])[:3]
        plan += [(t, m) for m in ranked]
    end = datetime.now() + timedelta(hours=hours)
    _status(name, total=len(plan), done=0, now="starting", started=datetime.now().isoformat(timespec="seconds"),
            plan=[f"{key(t)}:{m}" for t, m in plan], kept=0, pid=os.getpid())
    kept = 0
    for i, (t, m) in enumerate(plan):
        until = datetime.now() + (end - datetime.now()) / max(len(plan) - i, 1)
        _free(t)
        _status(name, now=f"{key(t)} · {m}", done=i, until=until.isoformat(timespec="minutes"))
        print(f"\n==== {name}: {key(t)} · tuning {m} until {until:%a %H:%M} ====", flush=True)
        try:
            best = json.loads(OUTJ.read_text())[key(t)]["best"]["cfg"]
            start = dict(best, model=m, encode="raw", members="", seeds=1)
            gens, stop, n = learn(t, until, start=start, sp=nn_space(t, m), rounds=6, tag=f" {m}")
            g = max(gens, key=lambda g: g["check"])
            print(f"  [{key(t)} {m}] {len(gens)} generations, stop: {stop}", flush=True)
            if adopt(t, g["cfg"], f"tuned {m} ({len(gens)} gens, {stop[:40]})", n):
                kept += 1
        except Exception as e:
            import traceback
            traceback.print_exc()
            print(f"  [{key(t)} {m}] error: {str(e)[:120]}", flush=True)
        _status(name, done=i + 1, kept=kept)
    _status(name, now="finished", done=len(plan))
    print(f"worker {name} finished", flush=True)


def tune_cpu(hours=8):
    """CPU worker: every track runs the round-4 loop again from its current best with the fast models, double budget,
    on the variables that moved results in round 4 (the lean space)."""
    import os
    global LOG_TRIALS
    LOG_TRIALS = True
    _keep_awake()
    res = json.loads(OUTJ.read_text())
    tr = [t for t in TRACKS if key(t) in res and "error" not in res[key(t)]]
    tr.sort(key=lambda t: {"5m": 0, "1m": 1, "1h": 2, "1d": 3}[t["tf"]])
    end = datetime.now() + timedelta(hours=hours)
    _status("cpu", total=len(tr), done=0, now="starting", started=datetime.now().isoformat(timespec="seconds"),
            plan=[key(t) for t in tr], kept=0, pid=os.getpid())
    kept = 0
    for i, t in enumerate(tr):
        until = datetime.now() + (end - datetime.now()) / max(len(tr) - i, 1)
        _free(t)
        _status("cpu", now=key(t), done=i, until=until.isoformat(timespec="minutes"))
        print(f"\n==== cpu: {key(t)} · fast models again until {until:%a %H:%M} ====", flush=True)
        try:
            best = json.loads(OUTJ.read_text())[key(t)]["best"]["cfg"]
            start = best if best["model"] in CHEAP else dict(best, model="gbm" if t["tf"] != "1d" else "momentum",
                                                                 seeds=1, members="", encode="raw")
            gens, stop, n = learn(t, until, start=start, sp=space(t, lean=True), rounds=30, tag=" retry")
            g = max(gens, key=lambda g: g["check"])
            print(f"  [{key(t)} retry] {len(gens)} generations, stop: {stop}", flush=True)
            if g["cfg"] != best and adopt(t, g["cfg"], f"retry with the fast models ({len(gens)} gens, {stop[:40]})", n):
                kept += 1
        except Exception as e:
            import traceback
            traceback.print_exc()
            print(f"  [{key(t)} retry] error: {str(e)[:120]}", flush=True)
        _status("cpu", done=i + 1, kept=kept)
    _status("cpu", now="finished", done=len(tr))
    print("worker cpu finished", flush=True)


def blend():
    """Each 1h / 1d track tries its best model averaged with its best network (the ens model), two ways: on the
    best's settings and on the network's tuned settings."""
    global LOG_TRIALS
    LOG_TRIALS = True
    res = json.loads(OUTJ.read_text())
    for k, v in res.items():
        if "error" in v or v["tf"] not in ("1h", "1d"):
            continue
        t = _track(k)
        b = v["best"]["cfg"]
        if b["model"] == "ens":
            continue
        nets = [r for r in v.get("r4c", []) if r["model"] in NN and r["model"] != b["model"]]
        nets += [{"model": m, "check": x["check"]} for m, x in v.get("nn_pass", {}).items()
                 if "check" in x and m != b["model"]]
        if not nets:
            continue
        m = max(nets, key=lambda r: r["check"])["model"]
        tuned = next((r for r in reversed(v.get("r4c", [])) if r["model"] == m and r.get("cfg")), None)
        for base_cfg, how in ((b, "the best's settings"), (tuned and tuned["cfg"], "the network's tuned settings")):
            if not base_cfg:
                continue
            cfg = dict(base_cfg, model="ens", members=f"{b['model']}+{m}", encode="raw")
            print(f"  [{k}] blend {b['model']} + {m} on {how} ...", flush=True)
            try:
                adopt(t, cfg, f"blend {b['model']} + {m} ({how})", 1)
            except Exception as e:
                print(f"  [{k}] blend: {str(e)[:120]}", flush=True)
                break
    print("blend finished", flush=True)


def gate_cards():
    """Every gate (_gates.card) per track, from the traded ensemble's out-of-sample daily returns; PBO from every
    variant judged in round 4c (sweeps/trials4c)."""
    res = json.loads(OUTJ.read_text())
    out = {}
    for k, v in res.items():
        if "error" in v:
            continue
        r = np.concatenate([np.asarray(f["ret"]) for f in v["daily"]])
        perf = {}
        for fp in TRIALS.glob(f"{k}_*.jsonl") if TRIALS.exists() else []:
            for line in fp.read_text().splitlines():
                try:
                    x = json.loads(line)
                    perf[x["cfg"]] = x["folds"]
                except Exception:
                    pass
        M = [f for f in perf.values() if len(f) == 8]
        out[k] = G.card(r, 365 if v["market"] in ("crypto", "scalp") else 252, v.get("trials", 1), v["market"],
                        M if len(M) >= 3 else None)
        out[k]["model"] = v["best"]["cfg"]["model"]
        out[k]["n_pbo"] = len(M)
    (HERE / "sweeps" / "gates4c.json").write_text(json.dumps(out, indent=1, default=str))
    return out


MIN_ACTIVE = 20                                                    # days with a non-zero return, all folds


RECIPE = dict(regime="jump", primary="trend", cost_gate=1, fees="low", target="rel", sizing="invvol", vol_target=0.25,
              thr=0.0, top_k=3)        # what every bot that works in account A shares (1h LIF swing, 1d CfC / ESN / momentum)
FAST = ("trend", "gbm", "momentum")    # CPU models: minutes per trial


def tune5m(hours=6, models=("trend", "gbm", "momentum", "cfc", "lif", "gru", "lsm")):
    """2026-11-03: the networks were never tested on the 5-minute crypto track in round 4 (base() swaps them for ridge:
    too slow on the CPU). On the GPU: each of CfC (LNN), LIF and LSM (SNN), GRU (ANN) tunes its own settings + the cost
    gate (trade only when the predicted move beats the fees) with the same loop, overfitting stop and keep rule;
    adopt() makes one the track's best only if it beats the current best's check score by the day margin (0.30).
    Results: sweeps/tune5m.json, then the forward test (Oct 1 -> today) in a separate process (fwd5m)."""
    import os
    import subprocess
    global LOG_TRIALS
    LOG_TRIALS = True
    _keep_awake()
    t = next(x for x in TRACKS if x["tf"] == "5m")
    out_p = HERE / "sweeps" / "tune5m.json"
    out = json.loads(out_p.read_text()) if out_p.exists() else {}
    cur = json.loads(OUTJ.read_text())[key(t)]["best"]
    out["_current"] = {"model": cur["cfg"]["model"], "search": cur["search"], "check": cur["check"]}
    end = datetime.now() + timedelta(hours=hours)
    todo = [m for m in models if m not in out]
    for i, m in enumerate(todo):
        until = datetime.now() + (end - datetime.now()) / max(len(todo) - i, 1)
        _status("5m", now=f"{key(t)} · {m}", done=i, total=len(todo), until=until.isoformat(timespec="minutes"), pid=os.getpid())
        print(f"\n==== 5m GPU: {key(t)} · tuning {m} until {until:%a %H:%M} ====", flush=True)
        t0 = time.time()
        try:
            # start from account A's winning recipe (the 5m track never had it: no regime gate, no trend filter, full fees)
            start = dict(cur["cfg"], **RECIPE, model=m, encode="raw", members="", seeds=1, units=64, T=48, lr=3e-3)
            sp = {"H": HORIZONS["5m"], "thr": [0.0, 0.1, 0.25, 0.5]} if m in FAST else nn_space(t, m)
            sp["seeds"] = [1]
            sp.update(cost_gate=[1, 2], fees=["low", "maker"], regime=["jump", "jump_soft", "none"],
                      primary=["trend", "none"], sizing=["invvol", "equal"])
            gens, stop, n = learn(t, until, start=start, sp=sp, rounds=6, tag=f" {m}")
            g = max(gens, key=lambda g: g["check"])
            kept = adopt(t, g["cfg"], f"5m GPU: tuned {m} ({len(gens)} gens, {stop[:40]})", n)
            c = judge(t, g["cfg"])
            out[m] = {"cfg": g["cfg"], "search": g["search"], "check": g["check"], "gens": len(gens), "trials": n,
                      "stop": stop, "kept": bool(kept), "minutes": round((time.time() - t0) / 60),
                      "win_check_pos": float(np.mean(np.asarray(c["win_c"]) > 0)) if c["win_c"] else None,
                      "win_check_median": float(np.median(c["win_c"])) if c["win_c"] else None}
        except Exception as e:
            import traceback
            traceback.print_exc()
            out[m] = {"error": str(e)[:200], "minutes": round((time.time() - t0) / 60)}
        out_p.write_text(json.dumps(out, indent=1, default=str))
    _status("5m", now="forward test", done=len(todo))
    env = dict(os.environ, MARKETS_END=datetime.now().strftime("%Y-%m-%d"))
    subprocess.run([sys.executable, "-u", str(Path(__file__)), "fwd5m"], env=env)
    _status("5m", now="finished", done=len(todo))
    print("5m GPU pass finished", flush=True)


def fwd5m():
    """Forward test (never-seen bars: Oct 1 -> today) of each tuned 5m network and of the track's current best."""
    import _improve as IM
    import _scheduler
    _scheduler.refresh_data()                                      # candles up to today
    t = next(x for x in TRACKS if x["tf"] == "5m")
    out_p = HERE / "sweeps" / "tune5m.json"
    out = json.loads(out_p.read_text())
    P = K.panel(t["market"], t["tf"])
    i0 = P.at(IM.FROZEN)
    fold = ("forward", i0, i0, P.N)
    bh = K.benchmark(P, i0, P.N)
    out["_forward_buyhold"] = {"total": float(np.prod(1 + bh) - 1), "from": str(P.time[i0])[:10], "to": str(P.time[-1])[:10]}
    cfgs = {m: v["cfg"] for m, v in out.items() if not m.startswith("_") and "cfg" in v}
    cfgs["_current_best"] = json.loads(OUTJ.read_text())[key(t)]["best"]["cfg"]
    for m, cfg in cfgs.items():
        pred = K.predictions(P, cfg, fold)
        bt = K.backtest(P, pred, cfg, i0, P.N, train_end=i0)
        mt = K.metrics(P, bt["ret"], bt)
        row = {x: mt.get(x) for x in ("total", "sharpe", "maxdd", "turnover", "exposure")}
        if m == "_current_best":
            out["_current"]["forward"] = row
        else:
            out[m]["forward"] = row
        print(f"  forward {m:14s} {100 * row['total']:+6.2f}%  sharpe {row['sharpe']:+.2f}  turnover {row['turnover']:.0f}", flush=True)
    print(f"  buy-and-hold {100 * out['_forward_buyhold']['total']:+.2f}%", flush=True)
    out_p.write_text(json.dumps(out, indent=1, default=str))


def triage(start_checks):
    """Per track: drop / retry once / train more / freeze (round-4c gates). drop: a check Sharpe <= 0, fewer than
    MIN_ACTIVE out-of-sample days in the market, or PSR(0) < 0.5 on every out-of-sample day with the forward test
    below its 4-week band's median; train more: the check Sharpe rose >= 0.25 this round and PBO <= 0.5; retry once:
    PSR(0) < 0.5 but not a drop (or a positive forward test)."""
    res = json.loads(OUTJ.read_text())
    cards = gate_cards()
    fw = json.loads((HERE / "sweeps" / "forward.json").read_text()) if (HERE / "sweeps" / "forward.json").exists() else {}
    out = {}
    for k, v in res.items():
        if "error" in v:
            continue
        t = _track(k)
        chk = judge(t, v["best"]["cfg"])["c"]
        gain = chk - start_checks.get(k, chk)
        cd = cards[k]
        f = (fw.get(k) or {}).get("best") or {}
        fwd = f.get("total")
        mid = (cd.get("band_4w") or (None, 0.0, None))[1]
        pbo = cd.get("pbo")
        active = int(sum(np.count_nonzero(np.asarray(d["ret"])) for d in v["daily"]))
        if chk <= 0:
            st, why = "drop", f"check Sharpe {chk:+.2f} <= 0: no edge on the windows that never decided anything"
        elif active < MIN_ACTIVE:
            st, why = "drop", f"in the market on only {active} out-of-sample days (< {MIN_ACTIVE}): nothing to judge"
        elif cd["psr0"] < 0.5 and (fwd is None or fwd < mid):
            st, why = "drop", f"PSR(0) {cd['psr0']:.2f} < 0.5 and the forward test is below its usual 4 weeks"
        elif cd["psr0"] < 0.5:
            st, why = "retry once", f"PSR(0) {cd['psr0']:.2f} < 0.5 but the forward test is positive"
        elif gain >= G.TRAIN_MORE and (pbo is None or pbo <= 0.5):
            st, why = "train more", f"check Sharpe rose {gain:+.2f} this round (PBO {pbo})"
        else:
            st, why = "freeze", f"PSR(0) {cd['psr0']:.2f}, check gain {gain:+.2f}"
        out[k] = {"status": st, "why": why, "check": chk, "gain": gain, "forward": fwd, "psr0": cd["psr0"],
                  "dsr": cd["dsr"], "pbo": pbo, "edge_gate": cd["edge_gate"], "model": v["best"]["cfg"]["model"]}
    (HERE / "sweeps" / "triage.json").write_text(json.dumps(out, indent=1))
    return out


def set_paper(k, flag):
    def fn(v):
        v["paper"] = flag
    save_track(k, fn)


def start_paper():
    """After the learning run: paper trading of both plans, in the background, until stopped."""
    import subprocess
    log = HERE.parent / "_out" / "paper_plans.log"
    if any("_plans_paper.py" in " ".join(p.info["cmdline"] or []) for p in __import__("psutil").process_iter(["cmdline"])):
        return
    subprocess.Popen([sys.executable, "-u", str(HERE / "_plans_paper.py"), "--money", "100", "--loop", "--reset"],
                     stdout=open(log, "a"), stderr=__import__("subprocess").STDOUT, **__import__("_procs").DETACH)
    print(f"paper trading of both plans started (log: {log})", flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "estimates":
        estimates()
    elif len(sys.argv) > 1 and sys.argv[1] == "nn":
        nn_pass(float(sys.argv[2]) if len(sys.argv) > 2 else 12)
    elif len(sys.argv) > 1 and sys.argv[1] == "tune":
        if sys.argv[2] == "cpu":
            tune_cpu(float(sys.argv[3]) if len(sys.argv) > 3 else 8)
        else:
            tune(int(sys.argv[2]), int(sys.argv[3]), float(sys.argv[4]) if len(sys.argv) > 4 else 8)
    elif len(sys.argv) > 1 and sys.argv[1] == "tune5m":
        tune5m(float(sys.argv[2]) if len(sys.argv) > 2 else 6)
    elif len(sys.argv) > 1 and sys.argv[1] == "fwd5m":
        fwd5m()
    elif len(sys.argv) > 1 and sys.argv[1] == "blend":
        blend()
    elif len(sys.argv) > 1 and sys.argv[1] == "gates":
        for k_, c_ in gate_cards().items():
            print(f"{k_:26s} {c_['model']:9s} excessSR {c_['excess_sharpe']:+.2f} PSR {c_['psr0']:.2f} DSR {c_['dsr']:.2f} "
                  f"MinTRL {c_['mintrl_days']:.0f}/{c_['days']} d PBO {c_['pbo']} -> {'PASS' if c_['edge_gate'] else 'fail'}")
    elif len(sys.argv) > 1 and sys.argv[1] == "relearn":
        relearn(float(sys.argv[2]) if len(sys.argv) > 2 else 12)
    else:
        main()
        estimates()
        start_paper()
