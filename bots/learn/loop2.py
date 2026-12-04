"""LOOP2: strict self-improvement round 2 on top of A+ with the X3 batch runner (spicesim batch).

Every test uses both simulation methods:
  * Las Vegas maps   -> "map": {"generate_players": [13, 14]} (39-42 stores, X4 generator), or the Default map
  * Monte Carlo hidden settings -> "sample_settings": true (dpc, k, penalty, rating, ... from the prior)
Fields: a500 = fixed 500 ticks; mc = game length sampled from the prior (30-600); t150 / t50 = guards;
default = organizers' Default map (24 stores, 12 teams). Variants share worlds (common random numbers):
all labels sit in one rotating config. Metrics per label: rel = score / median baseline score in the same
game (median, p10), paired = per-game median(label) / median(Aplus), zero-store seat count.

    uv run python -m learn.loop2 run NAME FIELD BLOCK GAMES '{"label": {param diff on A+}, ...}'
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
import os  # noqa: E402

EXE = Path(os.environ.get("SPICESIM") or REPO / "engine" / "build" / ("spicesim.exe" if sys.platform == "win32" else "spicesim"))
# Round 3+: LOOP_BASE=docs/results/LOOP2/a_plus2.json LOOP_REF=Aplus2 -> variants are diffs on that base
REF = os.environ.get("LOOP_REF", "Aplus")
OUT = REPO / "data" / "loop2"
LOG = REPO / "docs" / "results" / os.environ.get("LOOP_DIR", "LOOP2") / "hypotheses.jsonl"
A = json.loads((REPO / "docs/results/M7/m7a_confirm.json").read_text(encoding="utf-8"))["params"]
APLUS = json.loads((REPO / os.environ.get("LOOP_BASE", "docs/results/LOOP/a_plus.json")).read_text(encoding="utf-8"))["params"]
ZOO = ["zoo_aggressive", "zoo_passive", "zoo_undercut", "zoo_premium", "zoo_go", "zoo_random"]
BLOCKS = {"S0": 1_000_001, "S1": 2_000_001, "S2": 3_000_001}

FIELDS = {
    "a500": dict(map={"generate_players": [13, 14]}, settings={"playing_ticks": 500}, seats=15, zoo_seats=5),
    "mc": dict(map={"generate_players": [13, 14]}, settings={}, seats=15, zoo_seats=5),
    "t150": dict(map={"generate_players": [13, 14]}, settings={"playing_ticks": 150}, seats=15, zoo_seats=5),
    "t50": dict(map={"generate_players": [13, 14]}, settings={"playing_ticks": 50}, seats=15, zoo_seats=5),
    "default": dict(map="default", settings={"playing_ticks": 500}, seats=9, zoo_seats=3),
    "zoo10": dict(map={"generate_players": [13, 14]}, settings={"playing_ticks": 500}, seats=10, zoo_seats=10),
    "t16": dict(map={"generate_players": [10, 11]}, settings={"playing_ticks": 500}, seats=12, zoo_seats=4),
    "t24": dict(map={"generate_players": [16]}, settings={"playing_ticks": 500}, seats=18, zoo_seats=6),
}


def config(field: str, block: str, games: int, variants: dict, base: dict | None = None,
           extra: dict | None = None) -> dict:
    base = APLUS if base is None else base
    f = FIELDS[field]
    pols = [{"label": "baseline", "name": "baseline"}, {"label": REF, "name": "auction_a1", "params": base}]
    pols += [{"label": k, "name": "auction_a1", "params": {**base, **v}} for k, v in variants.items()]
    for k, v in (extra or {}).items():
        pols.append({"label": k, "name": "auction_a1", "params": v})
    return {"games": games, "seed0": BLOCKS[block], "shard_size": 1000, "threads": 12,
            "map": f["map"], "sample_settings": True,
            "settings": {"max_stores_per_team": 2, "auction": "SEQUENTIAL", **f["settings"]},
            "policies": pols, "seats": f["seats"], "rotate": True, "zoo": ZOO, "zoo_seats": f["zoo_seats"]}


def run(name: str, cfg: dict) -> Path:
    out = OUT / name
    out.mkdir(parents=True, exist_ok=True)
    cf = out.parent / f"{name}.json"
    cf.write_text(json.dumps(cfg), encoding="utf-8")
    subprocess.run([str(EXE), "batch", str(cf), str(out)], check=True, stdout=subprocess.DEVNULL)
    return out


def summarize(out: Path) -> dict:
    sys.path.insert(0, str(REPO / "bots"))
    from sim.load import load_shards, relative_to

    df = relative_to(load_shards(out), "baseline")
    ours = df[~df["label"].str.startswith("zoo_")]
    g = ours.groupby("label")
    per_game = ours.groupby(["game", "label"])["score"].median().unstack()
    paired = per_game.div(per_game[REF], axis=0)
    res = {}
    for lab, grp in g:
        res[lab] = {"median": round(float(grp["rel"].median()), 4), "p10": round(float(grp["rel"].quantile(0.1)), 4),
                    "paired": round(float(paired[lab].median()), 4), "paired_mean": round(float(paired[lab].mean()), 4),
                    "zero_store": int((grp["stores_won"] == 0).sum()), "seats": int(len(grp))}
    res["_games"] = int(df["game"].nunique())
    if "playing_ticks" in df:
        res["_ticks"] = sorted(df["playing_ticks"].unique().tolist())[:12]
    return res


def log(entry: dict) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def gates(out: Path, ref: str | None = None) -> dict:
    """B10 statistical gate (learn.gates) for every label vs ref: paired per-game ratio, bootstrap CI, sign test."""
    sys.path.insert(0, str(REPO / "bots"))
    from learn.gates import gate
    from sim.load import load_rows

    ref = ref or REF
    rows = [r for r in load_rows(out) if not r["label"].startswith("zoo_")]
    labels = sorted({r["label"] for r in rows} - {ref, "baseline"})
    res = {}
    for lab in labels:
        g = gate(rows, lab, ref, "baseline")
        res[lab] = {"median_ratio": round(g.median_ratio, 4), "ci": [round(g.ci_low, 4), round(g.ci_high, 4)],
                    "sign_p": round(g.sign_p, 4), "win_share": round(g.win_share, 3),
                    "p10_cand": round(g.p10_cand, 4) if g.p10_cand is not None else None,
                    "p10_ref": round(g.p10_ref, 4) if g.p10_ref is not None else None,
                    "zero": [g.zero_cand, g.zero_ref], "accept": g.accept, "reasons": g.reasons, "games": g.games}
        print(f"  GATE {lab:20s} x{g.median_ratio:.4f} CI [{g.ci_low:.4f},{g.ci_high:.4f}] sign p {g.sign_p:.3g} "
              f"p10 {g.p10_cand:.3f}/{g.p10_ref:.3f} zero {g.zero_cand}/{g.zero_ref} -> "
              f"{'ACCEPT' if g.accept else 'reject'}")
    return res


def record(hyp: str, name: str, field: str, block: str, variants: dict, stage: str, ref: str | None = None) -> dict:
    ref = ref or REF
    out = OUT / name
    summ = summarize(out)
    table(name, field, block, summ)
    gs = gates(out, ref)
    for lab, v in variants.items():
        if lab in gs:
            log({"hypothesis": hyp, "variant": lab, "params_diff": v, "stage": stage, "field": field,
                 "block": block, "seed0": BLOCKS[block], "games": summ["_games"],
                 "maps": "default" if FIELDS[field]["map"] == "default" else "las_vegas_generated",
                 "settings": "monte_carlo_sampled", "ref": ref,
                 "seat_median_vs_baseline": summ[lab]["median"], "seat_p10_vs_baseline": summ[lab]["p10"],
                 "ref_seat_median_vs_baseline": summ[ref]["median"], "zero_store": summ[lab]["zero_store"],
                 **{"gate_" + k: x for k, x in gs[lab].items()}})
    return gs


def main() -> None:
    _, cmd, name, field, block, games, variants = sys.argv[:7]
    hyp = sys.argv[7] if len(sys.argv) > 7 else name
    stage = sys.argv[8] if len(sys.argv) > 8 else ("tune" if block == "S0" else "validate")
    variants = json.loads(variants)
    if cmd == "run":
        run(name, config(field, block, int(games), variants))
    record(hyp, name, field, block, variants, stage)


def table(name: str, field: str, block: str, res: dict) -> None:
    print(f"{name} field={field} block={block} games={res['_games']} ticks={res.get('_ticks')}")
    ref = res[REF]
    for lab, r in sorted(((k, v) for k, v in res.items() if not k.startswith("_")), key=lambda kv: -kv[1]["median"]):
        print(f"  {lab:22s} med {r['median']:.4f} ({r['median'] / ref['median'] - 1:+.1%})  p10 {r['p10']:.4f} "
              f"({r['p10'] - ref['p10']:+.3f})  paired {r['paired']:.4f}  zero {r['zero_store']}  n {r['seats']}")


if __name__ == "__main__":
    main()
