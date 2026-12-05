"""X24: champion's game-length handling across lengths (run from bots/).

    uv run python ../docs/results/X24/length_sweep.py [games_per_field] [lengths]
base     = champion as committed (playing_ticks 500)
assumeA  = champion assuming A ticks until the contract-cap probe (prior_playing_ticks A): the auction runs on A
oracle   = champion told the true length (upper bound)
Finding that led here: prior 500 == exact 500 (the auction, before any probe, is where the length matters).
Paired CRN games, final shape (20 seats, 40-store maps), sniper auction regime, fields zoo/self/mix/smart9 + 'team' (champion, MATEI's bid models, research bots, zoo),
the game's playing_ticks fixed per row. Writes length_sweep.json next to this file.
"""
import json
import random
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from learn import compare  # noqa: E402

HERE = Path(__file__).resolve().parent
champ = json.loads((HERE.parents[2] / "workflow" / "champion.json").read_text(encoding="utf-8"))
P = dict(champ["params"])
assert P.get("playing_ticks") == 500, P.get("playing_ticks")
base = {"name": champ["strategy"], "params": P}
# "team" field: rivals = our whole team's work, not only X's: the current champion (jump bid, fills to 18), MATEI's
# bid-model candidates (workflow/candidates/bid_*.json on top of the champion, jump bid), the 4 research
# bots of workflow/opponents.json and the 6 zoo bots.
JUMP = {"jump": P.get("snipe_jump_min", 1500), "jump_max": P.get("snipe_jump_max", 3000)}


def _jumper(params):
    return {"name": "sniper", "params": {"inner": champ["strategy"], "inner_params": params, **JUMP}}


_cands = [json.loads(f.read_text(encoding="utf-8"))["params"]
          for f in sorted((HERE.parents[2] / "workflow" / "candidates").glob("bid_*.json"))]
_rest = [_jumper({**P, **c}) for c in _cands] + compare._research() + compare.ZOO
TEAM = ([_jumper(P)] * max(2, 18 - len(_rest)) + _rest)[:18]  # 18 rival seats, at least 2 champions
compare.FIELDS["team"] = TEAM
compare.FIELD_SEED["team"] = 5
_orig_field_of = compare.field_of
compare.field_of = lambda field, shape: TEAM if field == "team" else _orig_field_of(field, shape)

prior = {"name": champ["strategy"], "params": {**{k: v for k, v in P.items() if k != "playing_ticks"},
                                                 "prior_playing_ticks": 500}}


FIELDS = ["zoo", "self", "mix", "smart9", "team"]


def ci(rows, reps=2000):
    r = [x["cand"] / x["base"] for x in rows if x["base"] > 0]
    rng = random.Random(1)
    meds = sorted(statistics.median(rng.choices(r, k=len(r))) for _ in range(reps))
    means = sorted(statistics.mean(rng.choices(r, k=len(r))) for _ in range(reps))
    return dict(n=len(r), median=statistics.median(r), mean=statistics.mean(r),
                med_ci=(meds[int(.025 * reps)], meds[int(.975 * reps)]),
                mean_ci=(means[int(.025 * reps)], means[int(.975 * reps)]),
                p10=sorted(r)[len(r) // 10], better=sum(x > 1 for x in r) / len(r), worse=sum(x < 1 for x in r) / len(r))


def assumed(A):
    """champion assuming A ticks (prior: used until the contract-cap probe at PLAYING start, i.e. for the auction)"""
    return {"name": champ["strategy"], "params": {**{k: v for k, v in P.items() if k != "playing_ticks"},
                                                    "prior_playing_ticks": A}}


def main():
    games = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    lengths = [int(x) for x in (sys.argv[2] if len(sys.argv) > 2 else "100,200,300,400,450,500,550,600,800,1000").split(",")]
    assumes = [int(x) for x in (sys.argv[3] if len(sys.argv) > 3 else "50,200,300,400,600").split(",")]
    out = []
    for i, T in enumerate(lengths):
        start = 7_000_000 + 10_000 * i
        ov = {"playing_ticks": T}
        variants = [(f"assume{A}", assumed(A)) for A in assumes] + [("oracle", {"name": champ["strategy"], "params": {**P, "playing_ticks": T}})]
        row = {"T": T}
        for name, cand in variants:
            t0 = time.time()
            rows = compare.run(cand, base, games, FIELDS, workers=12, start=start, override=ov, regime="sniper")
            m = ci(rows)
            m["zero_cand"] = sum(r["cand_zero"] for r in rows)
            m["zero_base"] = sum(r["base_zero"] for r in rows)
            m["by_field"] = {f: statistics.median([r["cand"] / r["base"] for r in rows if r["field"] == f and r["base"] > 0]) for f in FIELDS}
            m["seconds"] = round(time.time() - t0)
            row[name] = m
            print(f"T={T:5d} {name:9s} median {m['median']:.4f} [{m['med_ci'][0]:.4f}, {m['med_ci'][1]:.4f}] "
                  f"mean {m['mean']:.4f} [{m['mean_ci'][0]:.4f}, {m['mean_ci'][1]:.4f}] p10 {m['p10']:.3f} "
                  f"better {m['better']:.0%} worse {m['worse']:.0%} zero {m['zero_cand']}/{m['zero_base']} ({m['seconds']}s) "
                  + " ".join(f"{f}:{v:.3f}" for f, v in m["by_field"].items()), flush=True)
        out.append(row)
        (HERE / "length_sweep.json").write_text(json.dumps({"games_per_field": games, "fields": FIELDS, "regime": "sniper",
                                                            "seed0": 7_000_000, "base": "champion (playing_ticks 500 exact)",
                                                            "rows": out}, indent=1))


if __name__ == "__main__":
    main()
