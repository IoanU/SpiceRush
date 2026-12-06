"""Follow ga_log.jsonl and print one line per NEW generation: best x value bidder, games, top 5, and the best
genome's differences from the value bidder. Also reports a crash in ga_run.txt.
    python watch.py [skip_gens]"""
import json, sys, time
from pathlib import Path

HERE = Path(__file__).parent
VB = {"valuation": "A1", "haircut": "0.19", "selection": "top x6", "cap": "relative g3",
      "never_dnq": "champion 6 rounds", "second_store_fallback": "last 8 rounds", "first_pick": "off",
      "opportunistic_cap": "off", "rival_aware_selection": "off", "game_length": "fixed 500 (champion)",
      "working_capital": "per store (champion)", "pricing": "guarded discount (champion)",
      "hold_price_until_stock": "on", "demand_estimate": "censored lower bound", "stock_buffer": "0.3",
      "cash_rescue": "on", "supply_S2": "front-load (champion)"}
seen = int(sys.argv[1]) if len(sys.argv) > 1 else 0
while True:
    lines = (HERE / "ga_log.jsonl").read_text(encoding="utf-8").splitlines() if (HERE / "ga_log.jsonl").exists() else []
    for l in lines[seen:]:
        d = json.loads(l)
        b = d["best"]
        diff = "; ".join(f"{k}: {v}" for k, v in b["genome"].items() if VB.get(k) != v) or "= value bidder"
        print(f"gen {d['gen']} ({d['secs']}s): best x{b['x_value_bidder']} on {b['games']} games | top5 {d['top5']} | "
              f"vs value bidder: {diff}", flush=True)
        seen += 1
    run = (HERE / "ga_run.txt").read_text(encoding="utf-8", errors="replace") if (HERE / "ga_run.txt").exists() else ""
    if "Traceback" in run:
        print("GA CRASHED: " + run[run.index("Traceback"):][-400:].replace("\n", " | "), flush=True)
        break
    if (HERE / "ga_final.json").exists() and (HERE / "ga_final.json").stat().st_mtime > time.time() - 7200 and seen >= 20:
        print("GA DONE", flush=True)
        break
    time.sleep(5)
