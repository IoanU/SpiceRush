"""M7 — self-improvement loop (team/PLAN.md §3.6, adapted from neuromorphic _learn4.py).

Contract: team/goal.json (read-only here). Optuna proposes parameters for the candidate policy;
each trial plays the SAME search games (common random numbers, paired vs the baseline); the
incumbent changes only if it clears a keep-bar that rises with the number of trials; every
`check_every` trials the incumbent is re-checked on held-out games; the loop stops when the
search-vs-held-out gap widens `gap_widen_in_a_row` checks in a row (overfitting) or at max_trials.
Every trial is appended to team/hypotheses.jsonl.

    uv run python -m learn.improve --trials 150 --tag m7a      (run it in the background)
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import optuna

from learn.compare import play_pair

REPO = Path(__file__).resolve().parents[2]
GOAL = REPO / "team" / "goal.json"
LOG = REPO / "team" / "hypotheses.jsonl"

SPACE = {  # name: (low, high, kind)
    "a1_haircut": (0.15, 0.8, "float"),
    "a1_wc_cycles": (0.0, 2.5, "float"),
    "s2_min_margin": (-0.1, 0.3, "float"),
    "stock_buffer_frac": (0.0, 0.3, "float"),
    "must_win_cap_frac": (0.3, 0.9, "float"),
    "must_win_rounds_left": (1, 6, "int"),
    "reserve_cash": (5000, 40000, "int"),
}


def games(split: str, n: int) -> list[int]:
    out, g = [], 0
    while len(out) < n:
        if (g % 10 < 7) == (split == "search"):
            out.append(g)
        g += 1
    return out


class Evaluator:
    def __init__(self, goal: dict, workers: int):
        self.goal = goal
        self.pool = ProcessPoolExecutor(max_workers=workers)
        self.base = goal["base"]

    def run(self, params: dict, split: str) -> dict:
        n = self.goal["search_games"] if split == "search" else self.goal["heldout_games"]
        gs = games(split, n)
        jobs = [(g, f) for f in self.goal["fields"] for g in gs]
        cand = {"name": self.goal["candidate_policy"], "params": {**self.goal["fixed_params"], **params}}
        rows = list(self.pool.map(play_pair, [j[0] for j in jobs], [j[1] for j in jobs], [cand] * len(jobs),
                                  [self.base] * len(jobs), [None] * len(jobs),
                                  [self.goal.get("regime", "cap")] * len(jobs),
                                  [self.goal.get("shape", "final")] * len(jobs), chunksize=8))
        ratios = sorted(r["cand"] / r["base"] for r in rows if r["base"] > 0)
        n_r = len(ratios)
        return {"median": statistics.median(ratios), "mean": sum(ratios) / n_r, "p10": ratios[n_r // 10],
                "extra_zero": sum(r["cand_zero"] - r["base_zero"] for r in rows), "n": n_r}


def objective_value(m: dict, goal: dict) -> float:
    """Search objective: the median ratio, penalised when a constraint is violated."""
    c = goal["constraints"]
    pen = max(0.0, c["p10_ratio_min"] - m["p10"]) * 2 + max(0, m["extra_zero"] - c["extra_zero_store_max"]) * 0.02
    return m["median"] - pen


def log(rec: dict) -> None:
    rec = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), **rec}
    with open(LOG, "a") as f:
        f.write(json.dumps(rec) + "\n")


def suggest(trial: optuna.Trial) -> dict:
    p = {}
    for k, (lo, hi, kind) in SPACE.items():
        p[k] = trial.suggest_int(k, lo, hi) if kind == "int" else trial.suggest_float(k, lo, hi)
    return p


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=None)
    ap.add_argument("--tag", default="m7")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    goal = json.loads(GOAL.read_text())
    max_trials = a.trials or goal["stop"]["max_trials"]
    ev = Evaluator(goal, a.workers)
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    n_tpe = int(max_trials * 0.6)
    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=a.seed))
    # the incumbent starts at the stack's defaults (A1 + rescue + S2 as committed)
    defaults = {"a1_haircut": 0.5, "a1_wc_cycles": 1.0, "s2_min_margin": 0.0, "stock_buffer_frac": 0.1,
                "must_win_cap_frac": 0.6, "must_win_rounds_left": 3, "reserve_cash": 20000}
    study.enqueue_trial(defaults)
    inc = {"params": defaults, "search": None, "check": None}
    gap_widen, last_gap, stop = 0, None, None
    t0 = time.time()
    for i in range(max_trials):
        if i == n_tpe:  # switch to CMA-ES around the best TPE point
            best = study.best_trial
            study.sampler = optuna.samplers.CmaEsSampler(x0={k: best.params[k] for k in SPACE}, seed=a.seed,  # noqa: x0 deprecated in 4.9 but kept (warm start)
                                                         warn_independent_sampling=False)
        trial = study.ask()
        params = suggest(trial)
        m = ev.run(params, "search")
        val = objective_value(m, goal)
        study.tell(trial, val)
        n = i + 1
        bar = goal["keep_bar"]["scale"] * 0.05 * math.sqrt(math.log(max(n, 3)))
        kept = inc["search"] is None or val >= inc["search"] + bar
        if kept:
            inc = {"params": params, "search": val, "search_m": m, "check": inc.get("check"), "trial": i}
        log({"tag": a.tag, "trial": i, "sampler": "tpe" if i < n_tpe else "cmaes", "params": params,
             "search": m, "objective": val, "keep_bar": bar, "kept": kept})
        print(f"[{a.tag}] trial {i:3d} obj {val:.4f} median {m['median']:.4f} p10 {m['p10']:.3f} zero {m['extra_zero']:+d}"
              f"{'  KEPT' if kept else ''}  ({time.time() - t0:.0f}s)", flush=True)
        if n % goal["check_every"] == 0 or n == max_trials:
            c = ev.run(inc["params"], "heldout")
            cval = objective_value(c, goal)
            gap = inc["search"] - cval
            gap_widen = gap_widen + 1 if last_gap is not None and gap > last_gap + 1e-9 else 0
            last_gap = gap
            inc["check"], inc["check_m"] = cval, c
            log({"tag": a.tag, "check_after": n, "incumbent": inc["params"], "search": inc["search"], "heldout": c,
                 "heldout_objective": cval, "gap": gap, "gap_widen": gap_widen})
            print(f"[{a.tag}] CHECK after {n}: held-out median {c['median']:.4f} p10 {c['p10']:.3f} zero {c['extra_zero']:+d}"
                  f" gap {gap:+.4f} widen {gap_widen}", flush=True)
            if gap_widen >= goal["stop"]["gap_widen_in_a_row"]:
                stop = "OVERFITTING STOP: search-heldout gap widened 3 checks in a row"
                break
    stop = stop or "max trials"
    res = {"tag": a.tag, "stop": stop, "trials": n, "incumbent": inc}
    out = REPO / "docs" / "results" / "M7"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{a.tag}_result.json").write_text(json.dumps(res, indent=1))
    log({"tag": a.tag, "final": res})
    print(f"[{a.tag}] {stop}; incumbent {inc['params']}", flush=True)


if __name__ == "__main__":
    main()
