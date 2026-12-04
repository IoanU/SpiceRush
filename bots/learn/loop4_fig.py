"""LOOP4 figure + charts.json from docs/results/LOOP4/hypotheses.jsonl (measured numbers only).

    uv run --group ml python -m learn.loop4_fig
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
D = REPO / "docs" / "results" / "LOOP4"


def main() -> None:
    rows = [json.loads(x) for x in (D / "hypotheses.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    rob = [r for r in rows if r["kind"] in ("robust", "rivals") and r["cand"] == "Aplus2" and r["ref"] == "A"]
    tune = [r for r in rows if r["kind"] == "tune"]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 6), gridspec_kw={"width_ratios": [3, 2]})
    lab = [r["field"].replace("regime=", "").replace(" t500", " · 500 ticks").replace(" mc", " · random length")
           for r in rob]
    med = [r["median"] for r in rob]
    err = [[r["median"] - r["ci"][0] for r in rob], [r["ci"][1] - r["median"] for r in rob]]
    a1.barh(range(len(rob)), [m - 1 for m in med], left=1, xerr=err, color="#ffad62", ecolor="#555")
    a1.axvline(1, color="k", lw=1)
    a1.set_yticks(range(len(rob)), lab, fontsize=9)
    a1.invert_yaxis()
    a1.set_xlabel("A+2 score ÷ champion A score, same game (median, 95% CI)")
    a1.set_title("A+2 beats the champion in every auction style and rival field")
    tl = [r["cand"] for r in tune]
    tm = [r["median"] for r in tune]
    terr = [[r["median"] - r["ci"][0] for r in tune], [r["ci"][1] - r["median"] for r in tune]]
    a2.barh(range(len(tune)), [m - 1 for m in tm], left=1, xerr=terr, color="#8a8f98", ecolor="#555")
    a2.axvline(1, color="k", lw=1)
    a2.axvline(1.015, color="#2e9d5b", ls="--", lw=1, label="accept bar +1.5 %")
    a2.set_yticks(range(len(tune)), tl)
    a2.invert_yaxis()
    a2.legend(loc="lower right", fontsize=8)
    a2.set_xlabel("variant ÷ A+2 (median, 95% CI)")
    a2.set_title("New ideas on top of A+2: none passed")
    fig.tight_layout()
    fig.savefig(D / "loop4.png", dpi=140)

    def pick(field):
        return next(r for r in rob if r["field"] == field)

    charts = {
        "explain": [
            {"t": "Does our best setting survive the sim's blind spots?",
             "d": "Our simulator's auction lets rivals bid up to their limit, while real teams snipe at the last "
                  "second. We replayed A+2 vs the champion with every bot sniping, with a mix, against more and "
                  "stronger rivals (even 12 copies of our own champion). 2,000 paired games per field."},
            {"t": "Strict gate",
             "d": "A change counts only if the 95% confidence interval of its per-game score ratio stays above 1, "
                  "the gain is at least 1.5%, the worst 10% of games do not get worse and no extra zero-store games appear."},
        ],
        "kpis": [
            {"label": "A+2 vs champion, all bots sniping, 500 ticks", "value": round(pick("regime=sniper t500")["median"], 3), "unit": "x"},
            {"label": "A+2 vs champion, 12 copies of the champion as rivals", "value": round(pick("12 combo-A rivals, regime=sniper t500")["median"], 3), "unit": "x"},
            {"label": "fields tested, A+2 ahead in", "value": f"{sum(r['gate'] for r in rob)}/{len(rob)}"},
            {"label": "new ideas accepted", "value": f"{sum(r['gate'] for r in tune)}/{len(tune)}"},
        ],
        "charts": [
            {"type": "bars", "title": "A+2 score ÷ champion score (median of paired games)",
             "labels": lab, "values": [round(m, 3) for m in med], "unit": "x",
             "caption": "Las Vegas maps (39-42 outposts), Monte Carlo hidden settings, 20 teams, 2 outposts each, sequential auctions."},
            {"type": "bars", "title": "New ideas on top of A+2 (median ratio, 1,000 games, mixed auction style)",
             "labels": tl, "values": [round(m, 3) for m in tm], "unit": "x",
             "caption": "frac = discount as a share of the best price; explore12 = longer price exploration; reserve20k = smaller cash reserve. All below the +1.5% bar."},
        ],
    }
    (D / "charts.json").write_text(json.dumps(charts, indent=1, ensure_ascii=False), encoding="utf-8")
    print("wrote", D / "loop4.png", D / "charts.json")


if __name__ == "__main__":
    main()
