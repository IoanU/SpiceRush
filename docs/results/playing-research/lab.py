"""Staged paired test: champion (T announced) vs champion + overrides, on the final shape.

    python lab.py NAME '{"param": value}' [games_per_field] [fields] [start_seed]
Prints per-field median/mean/p10/worst ratio and seconds; appends a JSON line to lab_results.jsonl.
"""
import json
import sys
import time
from pathlib import Path

REPO = Path(sys.argv[0]).resolve()  # unused; repo comes from cwd
sys.path.insert(0, str(Path.cwd()))
from learn import compare  # noqa: E402

_orig_resolve = compare.resolve_true


def _resolve(spec, settings):
    """Also accept "TRUE:<settings key>" (e.g. prior_dpc: "TRUE:demand_per_customer")."""
    spec = _orig_resolve({**spec, "params": {k: v for k, v in spec.get("params", {}).items()
                                              if not (isinstance(v, str) and v.startswith("TRUE:"))}}, settings) \
        if isinstance(spec, dict) and spec.get("params") else _orig_resolve(spec, settings)
    return spec


def _resolve_full(spec, settings):
    if isinstance(spec, str) or not spec.get("params"):
        return spec
    if "inner_params" in spec["params"]:  # sniper wrapper: resolve the wrapped policy's params
        inner = _resolve_full({"name": "x", "params": spec["params"]["inner_params"]}, settings)["params"]
        return {**spec, "params": {**spec["params"], "inner_params": inner}}
    extra = {k: settings[v[5:]] for k, v in spec["params"].items() if isinstance(v, str) and v.startswith("TRUE:")}
    out = _resolve(spec, settings)
    return {**out, "params": {**out["params"], **extra}}


compare.resolve_true = _resolve_full  # module level: re-applied in spawned workers

champ = json.loads((Path.cwd().parent / "workflow" / "champion.json").read_text(encoding="utf-8"))
base_params = {**champ["params"], "playing_ticks": "TRUE"}


def main():
    """python lab.py experiments.json [games_per_field] [fields] [start_seed]
    experiments.json = [{"name": ..., "over": {...}}, ...]"""
    exps = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    games = int(sys.argv[2]) if len(sys.argv) > 2 else 40
    fields = (sys.argv[3] if len(sys.argv) > 3 else "zoo,self,mix").split(",")
    start = int(sys.argv[4]) if len(sys.argv) > 4 else 0
    for e in exps:
        run_one(e["name"], dict(e["over"]), games, fields, start, e.get("base_over", {}), e.get("override"),
                e.get("regime", "cap"), e.get("cand_exact", False), e.get("cand_wrap"))


def boot_ci(rows, reps=2000):
    import random
    import statistics
    r = [x["cand"] / x["base"] for x in rows if x["base"] > 0]
    rng = random.Random(1)
    meds = sorted(statistics.median(rng.choices(r, k=len(r))) for _ in range(reps))
    means = sorted(statistics.mean(rng.choices(r, k=len(r))) for _ in range(reps))
    return (meds[int(0.025 * reps)], meds[int(0.975 * reps)]), (means[int(0.025 * reps)], means[int(0.975 * reps)]), \
        sum(1 for x in r if x > 1) / len(r), sum(1 for x in r if x < 1) / len(r)


def run_one(name, over, games, fields, start, base_over=None, override=None, regime="cap", cand_exact=False,
            cand_wrap=None):
    """regime: compare's auction regime (cap / sniper / mixed); cand_exact: wrap the candidate in the sniper
    with exact=True (value bid: the policy's amount is sent as is, as the live runtime does)."""
    strat = over.pop("_strategy", champ["strategy"])
    bp = dict(base_params)
    if override and "playing_ticks" in override:  # fixed T: give it literally (TRUE is not resolved inside the sniper)
        bp["playing_ticks"] = override["playing_ticks"]
    base = {"name": champ["strategy"], "params": {**bp, **(base_over or {})}}
    cand = {"name": strat, "params": {**bp, **over}}
    if cand_exact:  # the value bid / exact bid mode was removed (2026-12-05): live auctions are ascending
        raise NotImplementedError("cand_exact: the exact-bid sniper mode was removed (ascending live auction)")
    elif cand_wrap:  # sniper wrapper with extra params, e.g. {"jump": 1500, "jump_max": 3000}
        cand = {"name": "sniper", "params": {"inner": strat, "inner_params": cand["params"], **cand_wrap}}
    t0 = time.time()
    rows = compare.run(cand, base, games, fields, workers=10, start=start, override=override, regime=regime)
    rep = compare.report(rows)
    allm = compare.metrics(rows)
    dt = time.time() - t0
    print(f"== {name}  regime={regime}  games/field={games} start={start}  {dt:.0f}s")
    for k, m in list(rep.items()) + [("ALL", allm)]:
        print(f"  {k:14s} n={m['n']:4d} median {m['median_ratio']:.4f} mean {m['mean_ratio']:.4f} "
              f"p10 {m['p10_ratio']:.4f} worst {m['worst_ratio']:.4f} zero {m['extra_zero_store']:+d}")
    (mlo, mhi), (alo, ahi), win, loss = boot_ci(rows)
    print(f"  95% CI median [{mlo:.4f}, {mhi:.4f}]  mean [{alo:.4f}, {ahi:.4f}]  better {win:.0%} worse {loss:.0%}")
    with open(Path(__file__).with_name("lab_results.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"name": name, "over": over, "strategy": strat, "games": games, "fields": fields,
                            "start": start, "seconds": dt, "report": rep, "all": allm}) + "\n")


if __name__ == "__main__":
    main()
