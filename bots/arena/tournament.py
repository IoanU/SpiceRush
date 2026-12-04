"""Repeat matches with rotated seats and aggregate per bot spec (A/B testing).

    uv run python -m arena.tournament --games 6 --bots py:baseline \
        'py:baseline:{"use_cancel_trick":false}' "go:--contract-dur 5 --contract-qty 60"

Seat rotation: game i shifts the spec list by i positions, so every spec plays from every
team slot (team ids / names / auction tie-breaks do not bias the comparison).  Same-spec
duplicates are allowed (self-play).  Reports mean/median score, mean rank, stores won and
how often a spec ended with zero stores (DNQ risk) — judge on the median and the worst
case, not just the mean (Battlecode/Prosperity lesson: robust > lucky).
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from collections import defaultdict

from arena.match import REPO, run_match


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="arena.tournament")
    ap.add_argument("--bots", nargs="+", required=True)
    ap.add_argument("--games", type=int, default=4)
    ap.add_argument("--ticks", type=int, default=50)
    ap.add_argument("--tick-ms", type=int, default=500)
    ap.add_argument("--round-s", type=int, default=2)
    ap.add_argument("--auction-strategy", default="SEQUENTIAL", choices=["SEQUENTIAL", "ZONE_PARALLEL"])
    ap.add_argument("--game-json", default="{}")
    ap.add_argument("--label", default="tour")
    ap.add_argument("--server", default="http://127.0.0.1:8080")
    a = ap.parse_args(argv)

    per_spec: dict[str, list[dict]] = defaultdict(list)
    games = []
    for g in range(a.games):
        k = g % len(a.bots)
        bots = a.bots[k:] + a.bots[:k]
        s = run_match(bots, server=a.server, ticks=a.ticks, tick_ms=a.tick_ms, round_s=a.round_s,
                      auction_strategy=a.auction_strategy, game_overrides=json.loads(a.game_json),
                      label=f"{a.label}-g{g}", quiet=True)
        games.append(s)
        for r in s["standings"]:
            per_spec[r["bot"]].append(r)
        print(f"game {g + 1}/{a.games}: " + ", ".join(f"{r['bot'][:24]}={r['score']}" for r in s["standings"]))
    print()
    print(f"{'bot':<48} {'n':>3} {'mean':>9} {'median':>9} {'min':>9} {'rank':>5} {'stores':>6} {'0-store':>7}")
    rows = []
    for spec, rs in per_spec.items():
        scores = [r["score"] for r in rs]
        rows.append({"bot": spec, "n": len(rs), "mean": statistics.mean(scores),
                     "median": statistics.median(scores), "min": min(scores),
                     "mean_rank": statistics.mean(r["rank"] for r in rs),
                     "mean_stores": statistics.mean(r["stores"] for r in rs),
                     "zero_store_games": sum(1 for r in rs if r["stores"] == 0)})
    for r in sorted(rows, key=lambda r: -r["median"]):
        print(f"{r['bot'][:48]:<48} {r['n']:>3} {r['mean']:>9.0f} {r['median']:>9.0f} {r['min']:>9} "
              f"{r['mean_rank']:>5.2f} {r['mean_stores']:>6.2f} {r['zero_store_games']:>7}")
    out = REPO / "runs" / f"{time.strftime('%Y%m%d-%H%M%S')}-{a.label}-summary.json"
    out.write_text(json.dumps({"args": vars(a), "per_spec": rows, "games": games}, indent=2))
    print(f"\nsummary -> {out}")


if __name__ == "__main__":
    main()
