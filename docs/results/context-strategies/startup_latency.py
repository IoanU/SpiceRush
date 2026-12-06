"""Live check of the PLAYING-start fix: a short real-server game, then the delay from "phase=PLAYING" to each team's first
contract (server log). Practice game 2026-12-06: ours 1.8 s (tick 1), the top teams 50 ms (tick 0).
Run from bots/ with the bots venv:  python ../docs/results/context-strategies/startup_latency.py SERVER LOGFILE
"""
import json, re, sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from arena.match import run_match  # noqa: E402
from learn import replay  # noqa: E402


def cpp(bot):
    s = replay.spec_of(bot, 20)
    return f"cpp:{s['name']}:" + json.dumps(s.get("params", {}), separators=(",", ":"))


def main():
    server, log = sys.argv[1], Path(sys.argv[2])
    bots = [cpp("value_bidder_split")] * 4 + [cpp("champion")] * 2 + ["cpp:zoo_aggressive:{\"playing_ticks\":20}"] * 2
    s = run_match(bots, server=server, ticks=20, tick_ms=2000, round_s=2, label="startup-latency", quiet=True)
    print("game", s["gameId"], s["status"], s["out"])
    text = log.read_text(encoding="utf-8", errors="replace").splitlines()
    gid = f"game={s['gameId']} "
    t_play, first = None, {}
    for line in text:
        if gid not in line:
            continue
        ts = datetime.strptime(line[:12], "%H:%M:%S.%f")
        if "phase=PLAYING" in line and t_play is None:
            t_play = ts
        m = re.search(r"tick=(\d+) team=([^ ]+(?: [^ ]+)?) request=.*contract submitted", line)
        if t_play and m and m.group(2) not in first:
            first[m.group(2)] = ((ts - t_play).total_seconds(), int(m.group(1)))
    print("PLAYING at", t_play.time() if t_play else None)
    for team, (dt, tick) in sorted(first.items(), key=lambda kv: kv[1][0]):
        print(f"   {team:14} first contract after {dt * 1000:6.0f} ms (tick {tick})")


if __name__ == "__main__":
    main()
