"""Startup metrics, paired (same map/seed/auction): first-sale tick per store, gap between a team's stores,
cash in the first 30 ticks, revenue in the first 50 ticks, early stockout, score.
usage (from bots/): uv run python ../docs/results/econ-verify/startup_diag.py <games_per_field> '<variant overrides json>'"""
import json, sys, os, random, statistics as st
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
sys.path.insert(0, os.getcwd())
from learn import compare
from sim import engine
ROOT = Path(__file__).resolve().parents[3]
BASE = json.loads((ROOT / "workflow/champion.json").read_text())["params"]
OVR = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}

def run(g, field, params):
    others = compare.field_of(field, "final"); n = len(others) + 2
    rng = random.Random(7919 * g + compare.FIELD_SEED[field])
    seats = list(range(n)); rng.shuffle(seats); subj = sorted(seats[:2])
    m, s = compare._map(g, n, "final"), compare._settings(g); s["n_teams"] = n
    it = iter(others)
    pols = [{"name": "auction_a1", "params": params} if i in subj else next(it) for i in range(n)]
    r = engine.run_one({"map": m, "settings": s, "policies": pols, "seed": g, "trace": True})
    out = []
    for team in subj:
        rows = [x for x in r["ticks"] if x["team"] == team]
        stores = sorted({x["store_index"] for x in rows})
        first = {si: min((x["tick"] for x in rows if x["store_index"] == si and x["sold"] > 0), default=None) for si in stores}
        early = [x for x in rows if x["tick"] <= 50]
        cash = [t["cash"] for t in r["team_ticks"] if t["team"] == team and t["tick"] <= 30]
        f = [v for v in first.values() if v is not None]
        out.append(dict(stores=len(stores), first_max=max(f) if f else None, gap=(max(f) - min(f)) if len(f) > 1 else 0,
                        never=sum(v is None for v in first.values()),
                        rev50=sum(x["sold"] * x["price"] for x in early if x["price"] < 1e5),
                        stockout50=sum(1 for x in early if x["willing"] > 0 and x["sold"] < x["willing"]) / max(1, len(early)),
                        cash_min30=min(cash) if cash else None, score=r["scores"][team]))
    return out

def one(a):
    g, field = a
    return run(g, field, BASE), run(g, field, {**BASE, **OVR})

if __name__ == "__main__":
    games = int(sys.argv[1])
    jobs = [(g, f) for f in ("zoo", "self", "mix") for g in range(1400000, 1400000 + games)]
    with ProcessPoolExecutor(max_workers=max(1, (os.cpu_count() or 2) - 2)) as ex:
        res = list(ex.map(one, jobs, chunksize=2))
    for k, lab in ((0, "base"), (1, "variant")):
        rs = [t for r in res for t in r[k] if t["stores"] >= 2]
        med = lambda key: st.median(t[key] for t in rs if t[key] is not None)
        print(f"{lab:8s} teams(2 stores) {len(rs)} | last store first sale: median {med('first_max')}, p90 "
              f"{sorted(t['first_max'] for t in rs if t['first_max'] is not None)[int(.9*len(rs))]} | gap median {med('gap')} | "
              f"rev first 50 ticks {med('rev50'):,.0f} | stockout share t<=50 {st.mean(t['stockout50'] for t in rs):.2f} | "
              f"min cash t<=30 {med('cash_min30'):,.0f} | score {med('score'):,.0f}")
