"""B10 statistical gates: stop us from accepting a change because of lucky seeds.

Works on paired per-game results (same map, hidden settings and seed for both bots — common random
numbers, as `spicesim batch` and the loops produce). For each game we take the ratio
candidate_score / reference_score (each the median of that label's seats in that game) and ask:

  * bootstrap 95 % CI of the median paired ratio (resampling games, fixed RNG seed -> reproducible)
  * sign test: share of games the candidate wins, two-sided binomial p-value
  * worst decile (p10) of the candidate's ratio to the game's baseline vs the reference's

Gate (default, matches the loop rules): accept only if the CI's lower bound > 1.0 (a real gain), the
median gain >= min_gain, the p10 does not drop by more than max_p10_drop, and the zero-store count
does not rise.

    uv run python -m learn.gates ../data/x3/aplus-5k Aplus A            # candidate, reference
"""
from __future__ import annotations

import argparse
import math
import random
import statistics
from collections import defaultdict
from dataclasses import asdict, dataclass


@dataclass
class GateResult:
    games: int
    median_ratio: float
    ci_low: float
    ci_high: float
    win_share: float
    sign_p: float
    p10_cand: float | None
    p10_ref: float | None
    zero_cand: int
    zero_ref: int
    accept: bool
    reasons: list[str]


def _quantile(xs: list[float], q: float) -> float:
    s = sorted(xs)
    if not s:
        return float("nan")
    pos = (len(s) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def bootstrap_median_ci(xs: list[float], n_boot: int = 2000, alpha: float = 0.05, seed: int = 12345) -> tuple[float, float]:
    rng = random.Random(seed)
    n = len(xs)
    meds = sorted(statistics.median(rng.choices(xs, k=n)) for _ in range(n_boot))
    return _quantile(meds, alpha / 2), _quantile(meds, 1 - alpha / 2)


def sign_test_p(wins: int, n: int) -> float:
    """Two-sided exact binomial p-value for `wins` successes out of n at p = 0.5 (normal approx for n > 1000)."""
    if n == 0:
        return 1.0
    k = min(wins, n - wins)
    if n > 1000:
        z = (abs(wins - n / 2) - 0.5) / math.sqrt(n / 4)
        return min(1.0, math.erfc(z / math.sqrt(2)))
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def paired(rows: list[dict], cand: str, ref: str, base: str | None = None):
    """rows: dicts with game, label, score, stores_won. Returns per-game (cand/ref ratio, cand/base, ref/base, zeros)."""
    by = defaultdict(lambda: defaultdict(list))
    zeros = defaultdict(int)
    for r in rows:
        by[r["game"]][r["label"]].append(float(r["score"]))
        if int(r.get("stores_won", 1)) == 0 and r["label"] in (cand, ref):
            zeros[r["label"]] += 1
    ratios, cb, rb = [], [], []
    for g in sorted(by):
        d = by[g]
        if cand not in d or ref not in d:
            continue
        c, f = statistics.median(d[cand]), statistics.median(d[ref])
        if f > 0:
            ratios.append(c / f)
        if base and base != ref and base in d:  # p10 vs the reference itself would be a constant 1.0
            b = statistics.median(d[base])
            if b > 0:
                cb.append(c / b)
                rb.append(f / b)
    return ratios, cb, rb, zeros


def gate(rows: list[dict], cand: str, ref: str, base: str | None = None, min_gain: float = 0.015,
         max_p10_drop: float = 0.01, n_boot: int = 2000) -> GateResult:
    ratios, cb, rb, zeros = paired(rows, cand, ref, base)
    if not ratios:
        raise ValueError(f"no games with both {cand!r} and {ref!r}")
    med = statistics.median(ratios)
    lo, hi = bootstrap_median_ci(ratios, n_boot=n_boot)
    wins = sum(1 for x in ratios if x > 1.0)
    ties = sum(1 for x in ratios if x == 1.0)
    n_eff = len(ratios) - ties
    p = sign_test_p(wins, n_eff)
    p10c = _quantile(cb, 0.1) if cb else None
    p10r = _quantile(rb, 0.1) if rb else None
    reasons = []
    if lo <= 1.0:
        reasons.append(f"95% CI of the median ratio includes 1.0 ({lo:.4f}..{hi:.4f})")
    if med < 1 + min_gain:
        reasons.append(f"median gain {med - 1:+.2%} < {min_gain:.1%}")
    if p10c is not None and p10r is not None and p10c < p10r - max_p10_drop:
        reasons.append(f"worst decile drops {p10c:.3f} vs {p10r:.3f}")
    if zeros[cand] > zeros[ref]:
        reasons.append(f"more zero-store seats ({zeros[cand]} vs {zeros[ref]})")
    return GateResult(len(ratios), med, lo, hi, wins / max(1, n_eff), p, p10c, p10r, zeros[cand], zeros[ref],
                      not reasons, reasons)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("shards", help="batch output folder (spicesim batch)")
    ap.add_argument("candidate")
    ap.add_argument("reference")
    ap.add_argument("--base", default="baseline", help="label for the p10 comparison (default baseline)")
    ap.add_argument("--min-gain", type=float, default=0.015)
    a = ap.parse_args()
    from sim.load import load_rows
    res = gate(load_rows(a.shards), a.candidate, a.reference, a.base, a.min_gain)
    for k, v in asdict(res).items():
        print(f"{k:14s} {v}")


if __name__ == "__main__":
    main()
