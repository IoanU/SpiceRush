"""Diagnostics A (rating spiral with stock) and D (supply vs effective price) for a policy in final-shape games.
Paired-free: one policy on 2 subject seats of compare's final fields; engine trace per store-tick.
    uv run python ../docs/results/econ-verify/diag.py <games_per_field> [params-json-file] [label]   (run from bots/)
"""
import json, sys, os, random, statistics as st
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
sys.path.insert(0, os.getcwd())
from learn import compare
from sim import engine
ROOT = Path(__file__).resolve().parents[3]
PARAMS = json.loads(Path(sys.argv[2]).read_text()) if len(sys.argv) > 2 else json.loads((ROOT / "workflow/champion.json").read_text())["params"]
LABEL = sys.argv[3] if len(sys.argv) > 3 else "champion"
FIELDS = ["zoo", "self", "mix"]

def one(args):
    g, field = args
    others = compare.field_of(field, "final"); n = len(others) + 2
    rng = random.Random(7919 * g + compare.FIELD_SEED[field])
    seats = list(range(n)); rng.shuffle(seats); subj = sorted(seats[:2])
    m, s = compare._map(g, n, "final"), compare._settings(g); s["n_teams"] = n
    it = iter(others)
    pols = [{"name": "auction_a1", "params": PARAMS} if i in subj else next(it) for i in range(n)]
    r = engine.run_one({"map": m, "settings": s, "policies": pols, "seed": g, "trace": True})
    T = s["playing_ticks"]; out = []
    by = {}
    for x in r["ticks"]:
        if x["team"] in subj: by.setdefault(x["store_index"], []).append(x)
    for si, rows in by.items():
        rows.sort(key=lambda x: x["tick"])
        left = [x for x in rows if x["stock_before"] > x["sold"]]          # stock left after shopping -> fill 1
        stockout = [x for x in rows if x["willing"] > 0 and x["sold"] < x["willing"]]
        low_fill = [x for x in rows if x["willing"] > 0 and x["sold"] < 0.8 * x["willing"]]
        r0, r_end, r_min = rows[0]["rating_before"], rows[-1]["rating_after"], min(x["rating_after"] for x in rows)
        # spiral: rating ends <= 1.5 although >= 70 % of the store's ticks left stock on the shelf
        spiral = r_end <= 1.5 and len(left) >= 0.7 * len(rows)
        fall_with_stock = sum(1 for x in rows if x["stock_before"] > x["sold"] and x["rating_after"] < x["rating_before"] - 1e-9)
        out.append(dict(field=field, game=g, T=T, profit=r["store_profit"][si], r0=r0, r_end=r_end, r_min=r_min,
                        spiral=spiral, ticks=len(rows), stockout=len(stockout), low_fill=len(low_fill),
                        fall_with_stock=fall_with_stock, price_med=st.median(x["price"] for x in rows if x["price"] < 1e5) if any(x["price"] < 1e5 for x in rows) else None))
    cash = [t["cash"] for t in r["team_ticks"] if t["team"] in subj and 50 <= t["tick"] <= T - 50]
    return out, (st.mean(cash) if cash else None), [r["scores"][i] for i in subj]

if __name__ == "__main__":
    games = int(sys.argv[1])
    jobs = [(g, f) for f in FIELDS for g in range(100000, 100000 + games)]
    with ProcessPoolExecutor(max_workers=max(1, (os.cpu_count() or 2) - 2)) as ex:
        res = list(ex.map(one, jobs, chunksize=4))
    stores = [s for r in res for s in r[0]]; cash = [r[1] for r in res if r[1] is not None]
    n = len(stores); sp = [s for s in stores if s["spiral"]]; ok = [s for s in stores if not s["spiral"]]
    pt = lambda xs: st.median(s["profit"] / s["T"] for s in xs) if xs else None
    summ = dict(label=LABEL, games=len(res), stores=n,
                spiral_share=len(sp) / n, spiral_profit_per_tick=pt(sp), other_profit_per_tick=pt(ok),
                rating_end_median=st.median(s["r_end"] for s in stores),
                share_ticks_stockout=sum(s["stockout"] for s in stores) / sum(s["ticks"] for s in stores),
                share_ticks_fill_below_80=sum(s["low_fill"] for s in stores) / sum(s["ticks"] for s in stores),
                share_ticks_rating_fall_with_stock=sum(s["fall_with_stock"] for s in stores) / sum(s["ticks"] for s in stores),
                price_median=st.median(s["price_med"] for s in stores if s["price_med"]),
                idle_cash_mean_mid_game=st.mean(cash),
                by_field={f: dict(spiral_share=sum(s["spiral"] for s in stores if s["field"] == f) / max(1, sum(1 for s in stores if s["field"] == f)),
                                  rating_end=st.median(s["r_end"] for s in stores if s["field"] == f)) for f in FIELDS})
    print(json.dumps(summ, indent=1))
    (Path(__file__).parent / f"diag_{LABEL}.json").write_text(json.dumps(summ, indent=1))
