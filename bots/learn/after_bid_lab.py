"""X25 after-bid lab: paired CRN sims of PLAYING-phase params (final shape, 20 seats, sniper regime).

Per game the subject pair (2 seats) plays base and candidate on the same map / settings / seed / seats; the
candidate differs only in playing-phase params, so the auction must come out IDENTICAL in both runs: this is
checked per game (auction rows equal) and reported as `same_auction` %. Live jump bids are emulated by the
sniper wrapper for every champion-like seat (as X23/X24).

Base = champion + length_robust (playing_ticks 0, prior_playing_ticks 200) unless --base champion.
Fields: team (4 champions + MATEI's bid_*.json candidates + research + zoo, 18 rivals), mix, zoo, clone18.

  cd bots && uv run python -m learn.after_bid_lab ../data/x25/exp.json --games 300 --fields team,mix,zoo,clone18 \\
      --ticks 500 --start 11000000 --workers 16
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from learn import compare
from sim import engine

REPO = Path(__file__).resolve().parents[2]
CHAMP = json.loads((REPO / "workflow" / "champion.json").read_text(encoding="utf-8"))
LENGTH_ROBUST = {"playing_ticks": 0, "prior_playing_ticks": 200}
N_SUBJECT = 2


def sim_spec(params: dict) -> dict:
    """Live params -> sim policy; the live jump bid is emulated by the sniper wrapper."""
    inner = {k: v for k, v in params.items() if not k.startswith("snipe_")}
    return {"name": "sniper", "params": {"inner": CHAMP["strategy"], "inner_params": inner,
                                         "jump": int(params.get("snipe_jump_min", 1500)),
                                         "jump_max": int(params.get("snipe_jump_max", 3000))}}


def team_candidates() -> list[dict]:
    out = []
    for f in sorted((REPO / "workflow" / "candidates").glob("bid_*.json")):
        c = json.loads(f.read_text(encoding="utf-8"))
        out.append(sim_spec({**CHAMP["params"], **c["params"]}))
    return out


def field_of(field: str) -> list:
    champ = sim_spec(CHAMP["params"])
    if field == "clone18":
        return [champ] * 18
    if field == "team":
        core = [champ] * 4 + team_candidates() + compare._research()
        return core + compare.ZOO[: max(0, 18 - len(core))]
    return compare.field_of(field, "final")


FIELD_SEED = {"team": 8, "clone18": 5, "mix": 3, "zoo": 1}


def play_pair(g: int, field: str, cand: dict, base: dict, ticks: int) -> dict:
    compare.OVERRIDE.clear()
    compare.OVERRIDE.update({"playing_ticks": ticks, "snipe_prob": 1.0})
    others = field_of(field)
    n = len(others) + N_SUBJECT
    rng = random.Random(7919 * g + FIELD_SEED.get(field, 11))
    seats = list(range(n))
    rng.shuffle(seats)
    subject = sorted(seats[:N_SUBJECT])
    m, st = compare._map(g, n), compare._settings(g)
    st["n_teams"] = n
    out = {"game": g, "field": field}
    auctions = []
    for tag, spec in (("base", base), ("cand", cand)):
        pols, it = [], iter(others)
        for i in range(n):
            pols.append(compare.regime_spec(spec if i in subject else next(it), "sniper"))
        r = engine.run_one({"map": m, "settings": st, "policies": pols, "seed": g})
        sc = r["scores"]
        out[tag] = sum(sc[i] for i in subject) / N_SUBJECT
        out[tag + "_zero"] = sum(r["stores_won"][i] == 0 for i in subject)
        out[tag + "_rank"] = sum(1 + sum(1 for x in sc if x > sc[i]) for i in subject) / N_SUBJECT
        auctions.append(json.dumps(r["auction"], sort_keys=True))
    out["same_auction"] = auctions[0] == auctions[1]
    return out


def run(cand, base, games, field, ticks, workers, start):
    gs = list(range(start, start + games))
    with ProcessPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(play_pair, gs, [field] * games, [cand] * games, [base] * games, [ticks] * games,
                           chunksize=4))


def summarize(rows: list[dict]) -> dict:
    r = [x["cand"] / x["base"] for x in rows if x["base"] > 0]
    rng = random.Random(1)
    meds = sorted(statistics.median(rng.choices(r, k=len(r))) for _ in range(2000))
    means = sorted(statistics.mean(rng.choices(r, k=len(r))) for _ in range(2000))
    rs = sorted(r)
    return {"n": len(r), "median": statistics.median(r), "ci": [meds[50], meds[1949]],
            "mean": statistics.mean(r), "mean_ci": [means[50], means[1949]],
            "p10": rs[int(0.1 * len(rs))], "better": sum(x > 1 for x in r) / len(r),
            "worse": sum(x < 1 for x in r) / len(r),
            "extra_zero": sum(x["cand_zero"] - x["base_zero"] for x in rows),
            "same_auction": sum(x["same_auction"] for x in rows) / len(rows),
            "rank_base": statistics.mean(x["base_rank"] for x in rows),
            "rank_cand": statistics.mean(x["cand_rank"] for x in rows)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("experiments")
    ap.add_argument("--games", type=int, default=300)
    ap.add_argument("--fields", default="team,mix,zoo,clone18")
    ap.add_argument("--ticks", default="500")
    ap.add_argument("--start", type=int, default=11_000_000)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--base", default="length_robust", choices=["length_robust", "champion"])
    ap.add_argument("--out", default=str(REPO / "data" / "x25" / "after_bid_results.jsonl"))
    a = ap.parse_args()
    exps = json.loads(Path(a.experiments).read_text(encoding="utf-8"))
    bp = {**CHAMP["params"], **(LENGTH_ROBUST if a.base == "length_robust" else {})}
    base = sim_spec(bp)
    for e in exps:
        cand = sim_spec({**bp, **e["over"]})
        for ticks in [int(t) for t in a.ticks.split(",")]:
            for f in a.fields.split(","):
                t0 = time.time()
                s = summarize(run(cand, base, a.games, f, ticks, a.workers, a.start))
                print(f"{e['name']:<20} {a.base[:5]} T{ticks:<4} {f:<8} n={s['n']:5d} median {s['median']:.4f} "
                      f"[{s['ci'][0]:.4f}, {s['ci'][1]:.4f}] mean {s['mean']:.4f} [{s['mean_ci'][0]:.4f}, "
                      f"{s['mean_ci'][1]:.4f}] p10 {s['p10']:.3f} better {s['better']:.0%} worse {s['worse']:.0%} "
                      f"zero {s['extra_zero']:+d} same_auction {s['same_auction']:.1%} "
                      f"rank {s['rank_base']:.2f}->{s['rank_cand']:.2f} {time.time() - t0:.0f}s", flush=True)
                Path(a.out).parent.mkdir(parents=True, exist_ok=True)
                with open(a.out, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps({"name": e["name"], "over": e["over"], "base": a.base, "ticks": ticks,
                                         "field": f, "start": a.start, **s}) + "\n")


if __name__ == "__main__":
    main()
