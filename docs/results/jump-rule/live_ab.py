"""Live A/B on the real game server: value bidder vs value bidder + proportional jump (snipe_jump_headroom 0.5).

The sim cannot see the last shot (its auction clears at the runner-up's cap + 1), so this runs real spicebot_cpp
processes against a real server (local profile): real ascending auction, 500 ms cooldown, last-second shots.
Each game: 20 seats = 5 value bidder (A) + 5 value bidder + jump (B) + 10 rivals (2 champion, 2 champion matei,
2 rival-aware X23 = a bot that learns the field's prices, 2 M4 live top-3 with 2 shots per round, 1 C++
baseline, 1 zoo aggressive). Seats rotate every game; maps cycle over workflow/maps final20-s1..s4.
Per game: paired ratio median(B seats) / median(A seats); plus per-store prices paid and stores won.
Run from bots/:  python ../docs/results/jump-rule/live_ab.py GAMES [server] [round_s] [tick_ms]
Appends one JSON line per game to docs/results/jump-rule/live_ab.jsonl.
"""
import json, statistics, sys, threading, time

import httpx
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from arena.match import run_match  # noqa: E402
from arena.maps import map_path  # noqa: E402
from arena.match import LOCAL_TEAM_NAMES  # noqa: E402
from learn import replay  # noqa: E402

OUT = Path(__file__).with_name("live_ab.jsonl")


def cpp(bot):
    s = replay.spec_of(bot, 500)
    return f"cpp:{s['name']}:" + json.dumps(s.get("params", {}), separators=(",", ":"))


ROLES = ["A"] * 5 + ["B"] * 5 + ["champion"] * 2 + ["champion_matei"] * 2 + ["rival_aware"] * 2 + ["bid_live3"] * 2 + \
        ["cpp_baseline", "zoo_aggressive"]
SPEC = {"A": cpp("value_bidder"), "B": cpp("value_bidder_jump"), "champion": cpp("champion"),
        "champion_matei": cpp("champion_matei"), "rival_aware": cpp("rival_aware"), "bid_live3": cpp("bid_live3"),
        "cpp_baseline": "cpp:baseline:{\"playing_ticks\":500}", "zoo_aggressive": "cpp:zoo_aggressive:{\"playing_ticks\":500}"}
MAPS = ["final20-s1", "final20-s2", "final20-s3", "final20-s4"]


def prices(run_dir: Path, seat_role: dict) -> dict:
    """store prices paid per role from the run's game.json (closed auction rounds), if recorded."""
    out = {}
    for name in ("game.json", "results.json"):
        f = run_dir / name
        if not f.exists():
            continue
        txt = f.read_text(encoding="utf-8")
        try:
            d = json.loads(txt)
        except ValueError:
            continue
        rounds = d.get("auctionRounds") or d.get("auction") or (d.get("results") or {}).get("auctionRounds") or []
        for r in rounds if isinstance(rounds, list) else []:
            w = r.get("winnerTeamName") or r.get("winner")
            p = r.get("winningBid") or r.get("price") or r.get("highBid")
            if w in seat_role and p is not None:
                out.setdefault(seat_role[w], []).append(p)
        if out:
            break
    return out


LOCK = threading.Lock()
PLAY_SPEED = 10.0  # the PLAYING phase runs 10x faster (simulation clock); the auction stays at 1x (real timing)


def clock_keeper(server: str, stop: threading.Event):
    """auction at 1x, playing at PLAY_SPEED: the jump only acts in the auction, the play phase just has to finish."""
    h = {"X-Admin-Secret": "changeme-local"}
    with httpx.Client(base_url=server, headers=h, timeout=5) as c:
        while not stop.is_set():
            try:
                phase = c.get("/admin/status").json().get("phase")
                want = PLAY_SPEED if phase == "PLAYING" else 1.0
                if c.get("/admin/simulator/clock").json().get("speed") != want:
                    c.post("/admin/simulator/clock", json={"speed": want})
            except Exception:
                pass
            stop.wait(0.5)


def play(g: int, server: str, round_s: int, tick_ms: int):
    k = (g * 3) % len(ROLES)
    roles = ROLES[k:] + ROLES[:k]
    t0 = time.time()
    s = run_match([SPEC[r] for r in roles], server=server, ticks=500, tick_ms=tick_ms, round_s=round_s,
                  auction_strategy="SEQUENTIAL", game_overrides={"auctionMaxStoresPerTeam": 2},
                  label=f"jump-ab-g{g}", quiet=True, map_zip=map_path(MAPS[g % len(MAPS)]))
    if s["status"] != "FINISHED":
        print(f"g{g}: not finished {s['out']}", flush=True)
        return
    by_spec = {}
    seat_role = dict(zip(LOCAL_TEAM_NAMES, roles))  # seats map onto the local teams in order (arena.match)
    rows = []
    for row in s["standings"]:
        role = seat_role[row["team"]]
        rows.append({"team": row["team"], "role": role, "score": row["score"], "stores": row["stores"]})
        by_spec.setdefault(role, []).append(row["score"])
    a, b = statistics.median(by_spec["A"]), statistics.median(by_spec["B"])
    rec = {"g": g, "server": server, "map": MAPS[g % len(MAPS)], "ratio_B_over_A": round(b / a, 4) if a > 0 else None,
           "median": {r: statistics.median(v) for r, v in by_spec.items()},
           "stores": {r: sum(x["stores"] for x in rows if x["role"] == r) for r in by_spec},
           "zero_store": {r: sum(x["stores"] == 0 for x in rows if x["role"] == r) for r in by_spec},
           "prices": prices(Path(s["out"]), seat_role), "rows": rows, "out": str(s["out"]),
           "secs": round(time.time() - t0)}
    with LOCK:
        with OUT.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
        print(f"g{g} {rec['map']} ({rec['secs']}s): B/A x{rec['ratio_B_over_A']}  median A {a:,.0f}  B {b:,.0f}  "
              f"stores A {rec['stores']['A']} B {rec['stores']['B']}  0-store A {rec['zero_store']['A']} "
              f"B {rec['zero_store']['B']}", flush=True)


def worker(server: str, games: list, round_s: int, tick_ms: int):
    stop = threading.Event()
    t = threading.Thread(target=clock_keeper, args=(server, stop), daemon=True)
    t.start()
    try:
        for g in games:
            try:
                play(g, server, round_s, tick_ms)
            except Exception as e:  # one broken game must not stop the series
                print(f"g{g}: error {e!r}", flush=True)
    finally:
        stop.set()


def main():
    games = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    servers = (sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8081").split(",")
    round_s = int(sys.argv[3]) if len(sys.argv) > 3 else 2
    tick_ms = int(sys.argv[4]) if len(sys.argv) > 4 else 500
    done = {json.loads(l)["g"] for l in OUT.open(encoding="utf-8")} if OUT.exists() else set()
    todo = [g for g in range(games + len(done)) if g not in done][:games]
    ths = [threading.Thread(target=worker, args=(srv, todo[i::len(servers)], round_s, tick_ms)) for i, srv in enumerate(servers)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()


if __name__ == "__main__":
    main()