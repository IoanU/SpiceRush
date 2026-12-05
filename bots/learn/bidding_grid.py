"""MATEI bidding system: store selection (select_top_mult) x last-second jump bids, vs champion A.

Final-like paired games (learn.compare, shape final: 20 seats, 40-store maps), live-like auction regimes
(sniper: every seat races +1 at the deadline; mixed: zoo_go/zoo_aggressive bid up to their caps).
Candidate and base both A; the candidate adds selection and/or a jump bid.

    uv run python -m learn.bidding_grid --games 200 --out ../docs/results/bidding
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from learn import compare

ROOT = Path(__file__).resolve().parents[2]


def A() -> dict:
    return json.loads((ROOT / "workflow" / "champion.json").read_text(encoding="utf-8"))["params"]


def variant(sel: float = 0, jump: int = 0, jump_frac: float = 0, jump_max: int = 0, exact: bool = False,
            **inner_extra) -> dict:
    """sel -> select_top_mult; jump / jump_frac -> last-second jump bid (sniper wrapper); any other key is
    an inner param on top of A (e.g. select_min_owned, must_win_rounds_left)."""
    inner = {**A(), **({"select_top_mult": sel} if sel else {}), **inner_extra}
    if exact:  # value bid: the policy's amount is sent as is
        return {"name": "sniper", "params": {"inner": "auction_a1", "inner_params": inner, "exact": True}}
    if jump or jump_frac:
        return {"name": "sniper", "params": {"inner": "auction_a1", "inner_params": inner, "jump": jump,
                                              "jump_frac": jump_frac, "jump_max": jump_max}}
    return {"name": "auction_a1", "params": inner}


def key_of(v) -> str:
    return json.dumps(v, separators=(",", ":")) if isinstance(v, dict) else f"sel={v[0]} jump={v[1]}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=200)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--regimes", default="sniper,mixed")
    ap.add_argument("--fields", default="zoo,self,mix")
    ap.add_argument("--grid", default='[[0,300],[1.5,0],[3,0],[1.5,300],[3,300],[6,300]]')
    ap.add_argument("--override", default=None, help='settings JSON, e.g. {"snipe_prob": 1} = first price')
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--out", type=Path, default=Path("../docs/results/bidding"))
    a = ap.parse_args()
    base = {"name": "auction_a1", "params": A()}
    res = {}
    for regime in a.regimes.split(","):
        for v in json.loads(a.grid):
            cand = variant(**v) if isinstance(v, dict) else variant(*v)
            rows = compare.run(cand, base, a.games, a.fields.split(","), a.workers, start=a.start,
                               regime=regime, override=json.loads(a.override) if a.override else None)
            key = f"{regime} {key_of(v)}"
            res[key] = {}
            for f in a.fields.split(","):
                sub = [r for r in rows if r["field"] == f]
                res[key][f] = compare.metrics(sub)
                m = res[key][f]
                print(f"{key:60s} {f:7s} n={m['n']} median {m['median_ratio']:.3f} mean {m['mean_ratio']:.3f} "
                      f"p10 {m['p10_ratio']:.3f} worst {m['worst_ratio']:.3f} extra-zero {m['extra_zero_store']:+d}",
                      flush=True)
            a.out.mkdir(parents=True, exist_ok=True)
            (a.out / f"grid_{a.start}.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
