"""Competition-day preflight (task I5): is everything ready to play on the production server?

    uv run python -m arena.preflight --server https://PROD_URL --api-key-env SPICE_API_KEY
    uv run python -m arena.preflight                     # local rehearsal (127.0.0.1:8080, Team Alpha)

Read-only except `GET /teams/me`, which identifies the team (desired in LOBBY). The key is read from an
environment variable so it never lands in shell history, logs or files. Checks, in order:
  1. code: branch, clean tree, HEAD, champion.json params, unit tests
  2. server: /health, key valid (team name), phase, auctionSettings
  3. latency: 30 warm requests, p50/p90 (same client type as the sniper)
  4. clock: server-local offset from HTTP Date probes (same binary search as the sniper)
  5. prints the exact command to start the champion
Exit code 0 = all green, 1 = something must be fixed (printed with FAIL).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import subprocess
import sys
import time
from email.utils import parsedate_to_datetime

import httpx

from arena.match import REPO
from spicebot.sniper import ClockSync, next_probe_time

LOCAL_KEY = "alpha-key-0000000100000000000000"


def line(ok: bool | None, what: str, detail: str = "") -> bool:
    tag = {True: " OK ", False: "FAIL", None: "WARN"}[ok]
    print(f"[{tag}] {what}" + (f" — {detail}" if detail else ""))
    return ok is not False


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True).stdout.strip()


def check_cpp_binary(ch: dict) -> bool:
    """The C++ bot that run-champion.sh launches must be newer than the engine sources and accept the champion's
    params (a stale build rejects new params: 'cannot create policy ... unknown baseline param' -> exit 64)."""
    exe = REPO / "engine" / "build" / ("spicebot_cpp.exe" if os.name == "nt" else "spicebot_cpp")
    if not exe.is_file():
        return line(False, "C++ bot", f"{exe} missing: cmake --build engine/build --target spicebot_cpp")
    src = [f for d in ("policies", "bot", "src", "include") for f in (REPO / "engine" / d).rglob("*") if f.is_file()]
    newest = max(src, key=lambda f: f.stat().st_mtime)
    fresh = exe.stat().st_mtime >= newest.stat().st_mtime
    ok = line(True if fresh else None, "C++ bot build", "up to date" if fresh else
              f"older than {newest.relative_to(REPO)}: cmake --build engine/build --target spicebot_cpp")
    # unreachable server: the policy is created before the first connection, so params errors show at once
    p = subprocess.Popen([str(exe), "--server", "http://127.0.0.1:9", "--api-key", "preflight",
                          "--policy", ch["strategy"], "--params", json.dumps(ch["params"])],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        out = p.communicate(timeout=3)[0]
    except subprocess.TimeoutExpired:
        p.kill()
        out = p.communicate()[0]
    bad = "cannot create policy" in out or "unknown" in out and "param" in out
    return line(not bad, "C++ bot params", (out.strip().splitlines() or ["?"])[0] if bad else "champion params accepted") and ok


def check_code(run_tests: bool) -> bool:
    ok = True
    branch, head = git("rev-parse", "--abbrev-ref", "HEAD"), git("rev-parse", "--short", "HEAD")
    dirty = git("status", "--porcelain", "--", "bots/spicebot", "workflow/champion.json")
    ok &= line(not dirty, f"code {branch}@{head}", "bot code / champion.json have uncommitted changes" if dirty else "clean")
    ch = json.loads((REPO / "workflow" / "champion.json").read_text(encoding="utf-8"))
    line(True, "champion", f"strategy={ch['strategy']} params={json.dumps(ch['params'])}")
    if ch.get("runtime") == "cpp":
        ok &= check_cpp_binary(ch)
    if run_tests:
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x"], cwd=REPO / "bots",
                           capture_output=True, text=True)
        last = (r.stdout.strip().splitlines() or ["?"])[-1]
        ok &= line(r.returncode == 0, "unit tests", last)
    return ok


def check_server(c: httpx.Client) -> bool:
    ok = True
    try:
        h = c.get("/health").json().get("status")
        ok &= line(h == "UP", "server /health", str(h))
    except Exception as e:  # noqa: BLE001
        return line(False, "server reachable", repr(e))
    r = c.get("/teams/me")
    if r.status_code != 200:
        return line(False, "API key", f"HTTP {r.status_code} {r.text[:120]}")
    me = r.json()
    line(True, "API key", f"team={me.get('teamName')} display={me.get('displayName')} balance={me.get('balance')}")
    gs = c.get("/game/state").json()
    line(True, "game", f"phase={gs.get('phase')} tick={gs.get('tick')} stores={len(gs.get('stores') or [])} "
                       f"zones={len(gs.get('zones') or [])}")
    line(True, "auctionSettings", json.dumps(gs.get("auctionSettings")))
    return ok


def check_latency_clock(c: httpx.Client) -> bool:
    rtts = []
    clock = ClockSync()
    last = 0.0
    for i in range(30 + 16):
        now = time.time() * 1000
        if i >= 30:  # clock probes at the sniper's binary-search instants
            t = next_probe_time(now, last, clock.lo, clock.hi, (statistics.median(rtts) / 2), 2000)
            if t > now:
                time.sleep((t - now) / 1000)
        sent = time.time() * 1000
        t0 = time.perf_counter()
        r = c.get("/teams/me")
        rtts.append((time.perf_counter() - t0) * 1000)
        recv = time.time() * 1000
        last = sent
        if d := r.headers.get("date"):
            clock.observe_date(parsedate_to_datetime(d).timestamp() * 1000, sent, recv)
    xs = sorted(rtts[:30])
    p50, p90 = xs[15], xs[27]
    ok = line(p90 < 250, "latency", f"p50={p50:.1f} ms p90={p90:.1f} ms"
                                     + ("  (high: bids may land late; raise snipe_min_margin_ms)" if p90 >= 250 else ""))
    width = clock.hi - clock.lo
    if math.isfinite(width):
        mid = (clock.lo + clock.hi) / 2
        ok &= line(None if abs(mid) > 2000 else True, "clock offset (server - local)",
                   f"{mid:+.0f} ms ± {width / 2:.0f} ms (the sniper corrects for it; > 2 s means fix the PC clock)")
    else:
        line(None, "clock offset", "server sends no Date header; the sniper falls back to round-opening bounds")
    margin = min(400, max(30, 2 * p90 + 25))
    line(True, "sniper margin it will use", f"~{margin:.0f} ms before the deadline")
    return ok


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="arena.preflight")
    ap.add_argument("--server", default="http://127.0.0.1:8080")
    ap.add_argument("--api-key-env", default="SPICE_API_KEY", help="env var holding the team key")
    ap.add_argument("--no-tests", action="store_true")
    a = ap.parse_args(argv)
    key = os.environ.get(a.api_key_env)
    if not key:
        if "127.0.0.1" in a.server or "localhost" in a.server:
            key = LOCAL_KEY
        else:
            raise SystemExit(f"set the team key first:  $env:{a.api_key_env} = '<key>'  (PowerShell)")
    print(f"preflight against {a.server}\n")
    ok = check_code(not a.no_tests)
    with httpx.Client(base_url=a.server.rstrip("/"), headers={"X-Api-Key": key}, timeout=10) as c:
        ok &= check_server(c)
        ok &= check_latency_clock(c)
    print("\nstart the champion (from the repo root, Git Bash):")
    print(f"  bash scripts/run-champion.sh --server {a.server} --api-key \"${a.api_key_env}\" "
          "[--playing-ticks N if announced]")
    print("\nALL GREEN" if ok else "\nFIX THE FAIL LINES ABOVE BEFORE THE ROUND")
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
