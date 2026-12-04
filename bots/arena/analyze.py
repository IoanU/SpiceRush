"""Summarize a py bot's flight record (JSONL) tick by tick.

    uv run python -m arena.analyze ../runs/<run>/Team_Alpha/bot-*.jsonl
    uv run python -m arena.analyze ../runs/<run>            # every py bot in the run

Columns: tick, score, cash, per-store [rating inv/cap price], live contracts
(Q=queued, A=active), and the writes made after that tick (bids, contracts, cancels,
prices) with their HTTP status.  Use it to check that what the bot *meant* to do is what
the server *accepted*.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

from spicebot.paths import longpath


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def summarize(path: Path) -> None:
    recs = load(path)
    team = None
    for r in recs:
        if r.get("k") == "note" and r.get("what") == "finished":
            team = (r.get("me") or {}).get("teamName")
    print(f"== {path}  team={team}")
    tick = 0
    rows: dict[int, dict] = defaultdict(lambda: {"stores": {}, "contracts": [], "writes": []})
    auction_writes = []
    prices: dict[int, int] = {}
    for r in recs:
        if r.get("k") == "event":
            ev, d = r["event"], r["data"]
            if ev == "tick":
                tick = int(d["tick"])
                for e in d.get("leaderboard") or []:
                    if e.get("teamName") == team:
                        rows[tick]["score"], rows[tick]["cash"] = e["score"], e["balance"]
            elif ev == "market":
                for s in d.get("stores") or []:
                    rows[tick]["stores"][s["storeId"]] = (round(s["rating"], 3), s["usedShelfSpace"],
                                                         s["shelfCapacity"])
            elif ev == "contracts":
                rows[tick]["contracts"] = [f"{c['status'][0]}{c['contractId']}:{c['quantityPerTick']}x"
                                           f"{c['offeredPrice']}[{c.get('startTick')}-{c['endTick']}]"
                                           for c in d.get("contracts") or []]
        elif r.get("k") == "action":
            w = f"{r['method']} {r['path']} {json.dumps(r['body'], separators=(',', ':'))} -> {r['status']}"
            if r["path"].endswith("/pricing") and r["status"] == 200:
                prices[int(r["path"].split("/")[2])] = r["body"]["price"]
            if r["path"].startswith("/auction"):
                auction_writes.append(w)
            else:
                rows[tick]["writes"].append(w)
        elif r.get("k") == "note" and r.get("what") == "snipe":  # sniper thread bids (py + cpp bots)
            auction_writes.append(f"bid round {r.get('round')} amount {r.get('amount')} -> {r.get('status')}"
                                  f" {r.get('code') or ''} ({r.get('to_deadline_ms')} ms before close)")
        elif r.get("k") == "note" and r.get("what") in ("cancel", "cap_probe", "playing_start"):
            rows[tick]["writes"].append(f"note {r['what']} " + json.dumps(
                {k: v for k, v in r.items() if k not in ("k", "what", "t", "settings")}))
    print(f"auction writes: {len(auction_writes)}")
    for w in auction_writes[-12:]:
        print("   ", w)
    for t in sorted(rows):
        row = rows[t]
        stores = " ".join(f"s{sid}[{v[0]} {v[1]}/{v[2]}]" for sid, v in sorted(row["stores"].items()))
        print(f"t{t:>4} score={row.get('score', '-'):>8} cash={row.get('cash', '-'):>8} {stores} "
              f"| {' '.join(row['contracts'])}")
        for w in row["writes"]:
            print("        ", w)


def main(argv=None) -> None:
    args = argv or sys.argv[1:]
    for a in args:
        p = longpath(a)
        files = sorted(p.rglob("bot-*.jsonl")) if p.is_dir() else [p]
        for f in files:
            summarize(f)


if __name__ == "__main__":
    main()
