"""LOOP2 figure + charts.json from docs/results/LOOP2/hypotheses.jsonl (measured numbers only).

    uv run --group ml python -m learn.loop2_fig
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
D = REPO / "docs" / "results" / "LOOP2"


def main() -> None:
    rows = [json.loads(x) for x in (D / "hypotheses.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    tune = [r for r in rows if r["stage"] == "tune" and r["field"] == "a500"]
    tune.sort(key=lambda r: r["gate_median_ratio"])
    # parts of the accepted stack A+2 (final stage "hold_d5_thr250" = hold + d5_thr250; docs/results/LOOP2/a_plus2.json)
    acc = {"hold", "d5_thr250"}
    fig, ax = plt.subplots(figsize=(9, max(4, 0.28 * len(tune))))
    y = range(len(tune))
    med = [r["gate_median_ratio"] for r in tune]
    lo = [r["gate_median_ratio"] - r["gate_ci"][0] for r in tune]
    hi = [r["gate_ci"][1] - r["gate_median_ratio"] for r in tune]
    cols = ["#ffad62" if r["variant"] in acc else ("#7fb3d5" if r["gate_accept"] else "#8a8f98") for r in tune]
    ax.barh(list(y), [m - 1 for m in med], left=1, color=cols, xerr=[lo, hi], ecolor="#444", capsize=2)
    ax.axvline(1, color="#222", lw=1)
    ax.axvline(1.015, color="#c0392b", lw=1, ls="--", label="+1.5 % acceptance bar")
    ax.set_yticks(list(y), [r["variant"] for r in tune], fontsize=8)
    ax.set_xlabel("score vs A+ in the same game (median of per-game ratios, 95 % bootstrap CI)")
    ax.set_title(f"Round 2: {len(tune)} tweaks of A+ tried on 1,000 final-like games each — kept (orange): "
                 "hold price until stock + 5-credit discount from 250 ticks", fontsize=10)
    ax.legend(loc="lower right", fontsize=8)
    fig.tight_layout()
    fig.savefig(D / "loop2.png", dpi=130)

    vals = [r for r in rows if r["stage"] in ("validate", "final", "guard")]
    charts = {
        "explain": [
            "We took our best bot (A+) and tried small changes to its settings, one at a time.",
            "Each change played 1,000 practice games of the final's shape (20 teams, ~40 outposts, 500 ticks) on "
            "randomly generated maps (Las Vegas generator) with randomly drawn hidden rules (Monte Carlo).",
            "A change is kept only if it beats A+ in the same games with a 95 % confidence interval above 1.0, "
            "gains at least 1.5 %, does not hurt the worst games, and then holds on two fresh sets of games.",
        ],
        "kpis": [
            {"label": "tweaks tried", "value": len(tune)},
            {"label": "passed the first check", "value": sum(r["gate_accept"] for r in tune)},
            {"label": "kept after fresh games", "value": len(acc)},
            {"label": "practice games played", "value": sum(r["games"] for r in {(r["block"], r["field"], r["hypothesis"]): r
                                                                                  for r in rows}.values())},
        ],
        "charts": [{"type": "bar", "title": "Score vs A+ (1.0 = same)", "highlight": sorted(acc),
                    "data": [{"label": r["variant"], "value": r["gate_median_ratio"]} for r in tune]},
                   {"type": "bar", "title": "Validation on fresh games (score vs A+)",
                    "data": [{"label": f"{r['variant']} ({r['field']}, {r['block']})", "value": r["gate_median_ratio"]}
                             for r in vals]}],
    }
    (D / "charts.json").write_text(json.dumps(charts, indent=1), encoding="utf-8")
    print("wrote", D / "loop2.png", D / "charts.json")


if __name__ == "__main__":
    main()
