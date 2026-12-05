"""Paired CRN tests of rival-aware / aggressive variants against the champion (X23).

Every seat that runs the champion or a variant bids like the live bot: the sniper wrapper emulates the
last-second jump bid (snipe_jump_min/max -> jump/jump_max), and playing_ticks is known (500, as announced).
Auctions are first price (override snipe_prob 1: everyone pays its own sealed last-second bid).

Fields (18 rivals, 20 seats, 40-store maps, learn.compare shape "final"):
  zoo, self, mix                 learn.compare's fields (rivals bid +1..8 at the last second, or their caps in "mixed")
  clone9 / clone18               9 / 18 rivals are copies of the champion (same selection + random jump 1500-3000)
  arms9                          9 rivals jump much higher (U[5000, 15000]) + 5 baselines + 4 zoo: an arms race

    cd bots && uv run python -m learn.rival_lab experiments.json --games 500 --fields mix,clone18 --start 7000000
experiments.json = [{"name": ..., "over": {param: value}}, ...]  ("over" = changes to the champion's params;
snipe_jump_min/max in "over" change the emulated jump). Prints per field / regime: median ratio with 95 % CI,
mean, p10, better %, extra zero-store games, and our mean rank change; writes rival_lab_results.jsonl.
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import time
from pathlib import Path

from learn import compare
from sim import engine

REPO = Path(__file__).resolve().parents[2]
CHAMP = json.loads((REPO / "workflow" / "champion.json").read_text(encoding="utf-8"))
T = 500


def sim_spec(params: dict, jmin: int | None = None, jmax: int | None = None) -> dict:
    """Live params -> sim policy: the jump bid is emulated by the sniper wrapper (as between_rounds.sim_spec)."""
    inner = {k: v for k, v in params.items() if not k.startswith("snipe_jump_")}
    inner["playing_ticks"] = T
    jmin = int(params.get("snipe_jump_min", 1500) if jmin is None else jmin)
    jmax = int(params.get("snipe_jump_max", 3000) if jmax is None else jmax)
    return {"name": "sniper", "params": {"inner": CHAMP["strategy"], "inner_params": inner, "jump": jmin, "jump_max": jmax}}


_orig_field_of = compare.field_of


def field_of(field: str, shape: str) -> list:
    champ = sim_spec(CHAMP["params"])
    if field == "clone18":
        return [champ] * 18
    if field == "clone9":
        return [champ] * 9 + ["baseline"] * 5 + compare.ZOO[:4]
    if field == "arms9":
        return [sim_spec(CHAMP["params"], 5000, 15000)] * 9 + ["baseline"] * 5 + compare.ZOO[:4]
    if field == "team":  # our team's bots: 4 champions + MATEI's bid-model candidates + research + zoo up to 18
        core = [champ] * 4 + team_candidates() + compare._research()
        return core + compare.ZOO[: max(0, 18 - len(core))]  # 18 rivals (20 seats with the pair)
    return _orig_field_of(field, shape)


def team_candidates() -> list[dict]:
    """workflow/candidates/bid_*.json on top of the champion's params, each with the champion's jump bid."""
    out = []
    for f in sorted((REPO / "workflow" / "candidates").glob("bid_*.json")):
        c = json.loads(f.read_text(encoding="utf-8"))
        out.append(sim_spec({**CHAMP["params"], **c["params"]}))
    return out


compare.field_of = field_of  # module level: re-applied in the spawned workers
for k, v in {"clone18": 5, "clone9": 6, "arms9": 7, "team": 8}.items():
    compare.FIELD_SEED.setdefault(k, v)

_orig_play_pair = compare.play_pair


def play_pair(g, field, cand, base, override=None, regime="cap", shape="final"):
    """compare.play_pair + our seats' mean rank (1 = best) in both runs."""
    compare.OVERRIDE.clear()
    compare.OVERRIDE.update(override or {})
    others = compare.field_of(field, shape)
    n = len(others) + compare.N_SUBJECT
    rng = random.Random(7919 * g + compare.FIELD_SEED[field])
    seats = list(range(n))
    rng.shuffle(seats)
    subject = sorted(seats[:compare.N_SUBJECT])
    m, st = compare._map(g, n, shape), compare._settings(g)
    st["n_teams"] = n
    out = {"game": g, "field": field, "regime": regime}
    for tag, spec in (("base", base), ("cand", cand)):
        pols, it = [], iter(others)
        for i in range(n):
            pols.append(compare.regime_spec(spec if i in subject else next(it), regime))
        r = engine.run_one({"map": m, "settings": st, "policies": pols, "seed": g})
        sc = r["scores"]
        out[tag] = sum(sc[i] for i in subject) / compare.N_SUBJECT
        out[tag + "_zero"] = sum(r["stores_won"][i] == 0 for i in subject)
        out[tag + "_rank"] = sum(1 + sum(1 for x in sc if x > sc[i]) for i in subject) / compare.N_SUBJECT
    return out


compare.play_pair = play_pair


def summarize(rows: list[dict]) -> dict:
    r = [x["cand"] / x["base"] for x in rows if x["base"] > 0]
    rng = random.Random(1)
    meds = sorted(statistics.median(rng.choices(r, k=len(r))) for _ in range(2000))
    rs = sorted(r)
    return {"n": len(r), "median": statistics.median(r), "ci": (meds[50], meds[1949]), "mean": statistics.mean(r),
            "p10": rs[int(0.1 * len(rs))], "better": sum(x > 1 for x in r) / len(r), "worse": sum(x < 1 for x in r) / len(r),
            "extra_zero": sum(x["cand_zero"] - x["base_zero"] for x in rows),
            "rank_base": statistics.mean(x["base_rank"] for x in rows),
            "rank_cand": statistics.mean(x["cand_rank"] for x in rows)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("experiments")
    ap.add_argument("--games", type=int, default=200)
    ap.add_argument("--fields", default="mix,clone18")
    ap.add_argument("--regimes", default="sniper")
    ap.add_argument("--start", type=int, default=7_000_000)
    ap.add_argument("--workers", type=int, default=12)
    a = ap.parse_args()
    exps = json.loads(Path(a.experiments).read_text(encoding="utf-8"))
    base = sim_spec(CHAMP["params"])
    override = {"playing_ticks": T, "snipe_prob": 1.0}
    for e in exps:
        cand = sim_spec({**CHAMP["params"], **e["over"]})
        for reg in a.regimes.split(","):
            for f in a.fields.split(","):
                t0 = time.time()
                rows = compare.run(cand, base, a.games, [f], a.workers, start=a.start, override=override, regime=reg)
                s = summarize(rows)
                print(f"{e['name']:<22} {reg:<6} {f:<8} n={s['n']:4d} median {s['median']:.4f} "
                      f"[{s['ci'][0]:.4f}, {s['ci'][1]:.4f}] mean {s['mean']:.4f} p10 {s['p10']:.3f} "
                      f"better {s['better']:.0%} worse {s['worse']:.0%} zero {s['extra_zero']:+d} "
                      f"rank {s['rank_base']:.2f}->{s['rank_cand']:.2f}  {time.time() - t0:.0f}s", flush=True)
                with open(Path(__file__).with_name("rival_lab_results.jsonl"), "a", encoding="utf-8") as fh:
                    fh.write(json.dumps({"name": e["name"], "over": e["over"], "regime": reg, "field": f,
                                         "start": a.start, **s}) + "\n")


if __name__ == "__main__":
    main()
