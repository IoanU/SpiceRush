"""Run one fully automated local match against the real game server.

    uv run python -m arena.match --bots py:baseline go go go
    uv run python -m arena.match --bots 'py:baseline:{"value_haircut":0.7}' py:baseline go \
        --ticks 50 --tick-ms 500 --round-s 2 --auction-strategy SEQUENTIAL

Bot specs (one per seat; seats map onto the seeded local teams in order):
  py:<strategy>[:<json params>]   our Python bot (spicebot) from THIS checkout, e.g. py:baseline
  py@<git ref>:<strategy>[:<json>] the bot code as of a commit/branch/tag (git archive snapshot under
                                  runs/.snapshots/<sha>), e.g. py@main:baseline, py@origin/exp/C001:baseline
  go[:<extra flags>]              the reference Go playbot (build it: scripts/build-playbot.sh)
  cpp[:<policy>[:<json>]]         our C++ live bot (engine/build/spicebot_cpp), e.g. cpp:fixed
  cpp@<git ref>:<policy>[:<json>] C++ bot built once from the specified revision
  none                            seat on the roster but no bot connects (tests DNS handling)

Requires the server running with the `local` profile (scripts/run-server.sh).
Writes everything to runs/<timestamp>-<label>/ : game.json, results.json, summary.json,
<team>.log (bot stdout/stderr) and <team>/bot-*.jsonl (flight records of py bots).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import shutil
import tempfile
from functools import lru_cache
import io
import subprocess
import sys
import tarfile
import time
from dataclasses import dataclass
from pathlib import Path

from arena.admin import LOCAL_TEAM_NAMES, Admin

REPO = Path(__file__).resolve().parents[2]
BOTS_DIR = REPO / "bots"
PLAYBOT_BIN = REPO / "playbot" / ("bot.exe" if os.name == "nt" else "bot")
CPPBOT_BIN = (Path(os.environ["SPICE_CPPBOT_BIN"]) if os.environ.get("SPICE_CPPBOT_BIN")  # e.g. a debug build
              else REPO / "engine" / "build" / ("spicebot_cpp.exe" if os.name == "nt" else "spicebot_cpp"))


@dataclass
class Seat:
    team: str
    key: str
    spec: str
    label: str


def resolve_ref(ref: str) -> str:
    r = subprocess.run(["git", "rev-parse", "--verify", f"{ref}^{{commit}}"], cwd=str(REPO),
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"unknown git ref {ref!r}: {r.stderr.strip()}")
    return r.stdout.strip()


def snapshot_bots(ref: str) -> Path:
    """Extract bots/ as of `ref` (immutable per commit) and return its bots/ directory."""
    sha = resolve_ref(ref)
    root = REPO / "runs" / ".snapshots" / sha[:12]
    if not (root / "bots" / "spicebot").exists():
        root.parent.mkdir(parents=True, exist_ok=True)
        tar = subprocess.run(["git", "archive", "--format=tar", sha, "bots"], cwd=str(REPO),
                             capture_output=True, check=True).stdout
        with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
            ready = Path(tmp) / "ready"
            ready.mkdir()
            with tarfile.open(fileobj=io.BytesIO(tar)) as tf:
                tf.extractall(ready, filter="data")
            try:
                ready.rename(root)
            except OSError:
                if not (root / "bots" / "spicebot").is_dir():
                    raise
    return root / "bots"


@lru_cache(maxsize=32)
def snapshot_cpp(sha: str) -> Path:
    cache = REPO / "runs" / ".cpp-snapshots"
    cache.mkdir(parents=True, exist_ok=True)
    inputs = subprocess.check_output(["git", "rev-parse", f"{sha}:engine",
                                     f"{sha}:game-server/src/main/resources/config"], cwd=REPO)
    target = cache / hashlib.sha256(inputs).hexdigest()[:20] / CPPBOT_BIN.name
    if target.is_file():
        return target
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        root = Path(tmp)
        data = subprocess.check_output(["git", "archive", sha, "engine",
                                        "game-server/src/main/resources/config"], cwd=REPO)
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            archive.extractall(root, filter="data")
        build = root / "build"
        configure = ["cmake", "-S", str(root / "engine"), "-B", str(build)]
        if os.name == "nt":
            configure += ["-G", "MinGW Makefiles"]
        subprocess.run(configure, check=True)
        subprocess.run(["cmake", "--build", str(build), "--target", "spicebot_cpp", "-j", "4"], check=True)
        ready = root / "ready"
        ready.mkdir()
        shutil.copy2(build / CPPBOT_BIN.name, ready / CPPBOT_BIN.name)
        try:
            ready.rename(target.parent)
        except OSError:
            if not target.is_file():
                raise
    return target


def bot_command(seat: Seat, server: str, ticks: int, out: Path, extra_py: list[str],
                tell_bots: bool = False) -> tuple[list[str], Path] | None:
    kind, _, rest = seat.spec.partition(":")
    if kind == "py" or kind.startswith("py@"):
        cwd = snapshot_bots(kind[3:]) if kind.startswith("py@") else BOTS_DIR
        strategy, _, params = rest.partition(":")
        cmd = [sys.executable, "-m", "spicebot", "--server", server, "--api-key", seat.key,
               "--strategy", strategy or "baseline",
               "--log-dir", str(out / seat.team.replace(" ", "_"))]
        if tell_bots:  # default: bots must infer the game settings, as in the competition
            cmd += ["--playing-ticks", str(ticks)]
        if params:
            cmd += ["--params", params]
        return cmd + extra_py, cwd
    if kind == "go":
        if not PLAYBOT_BIN.exists():
            raise SystemExit(f"reference bot not built: run scripts/build-playbot.sh ({PLAYBOT_BIN})")
        return [str(PLAYBOT_BIN), "--server", server, "--api-key", seat.key] + shlex.split(rest), BOTS_DIR
    if kind == "cpp" or kind.startswith("cpp@"):
        binary = snapshot_cpp(resolve_ref(kind[4:])) if kind.startswith("cpp@") else CPPBOT_BIN
        if not binary.exists():
            raise SystemExit(f"C++ bot not built: cmake --build engine/build ({CPPBOT_BIN})")
        policy, _, params = rest.partition(":")
        cmd = [str(binary), "--server", server, "--api-key", seat.key, "--policy", policy or "fixed",
               "--log-dir", str(out / seat.team.replace(" ", "_"))]
        if tell_bots:
            cmd += ["--playing-ticks", str(ticks)]
        if params:
            cmd += ["--params", params]
        return cmd, BOTS_DIR
    if kind == "none":
        return None
    raise SystemExit(f"unknown bot spec {seat.spec!r}")


def run_match(bots: list[str], server: str = "http://127.0.0.1:8080", ticks: int = 50,
              tick_ms: int = 500, round_s: int = 2, starting_balance: int = 100_000,
              auction_strategy: str = "SEQUENTIAL", game_overrides: dict | None = None,
              label: str = "match", runs_dir: Path = REPO / "runs", extra_py: list[str] | None = None,
              connect_timeout_s: float = 40.0, quiet: bool = False, tell_bots: bool = False, settle_s: float = 6.0,
              map_zip: str | Path | None = None) -> dict:
    admin = Admin(server)
    if not admin.health():
        raise SystemExit(f"server not healthy at {server} (start it with scripts/run-server.sh)")
    if len(bots) > len(LOCAL_TEAM_NAMES):
        raise SystemExit(f"at most {len(LOCAL_TEAM_NAMES)} seats (competition day: 20)")
    out = runs_dir / f"{time.strftime('%Y%m%d-%H%M%S')}-{label}"
    out.mkdir(parents=True, exist_ok=True)
    keys = admin.team_keys(len(bots))  # creates/re-keys local teams 9-20 when needed
    team_ids = {t["name"]: int(t["id"]) for t in admin.teams()}
    seats = [Seat(team, key, spec, f"{i}:{spec}") for i, ((team, key), spec)
             in enumerate(zip(keys.items(), bots))]
    map_id, n_stores = None, 24  # None = the server's Default map (24 stores)
    if map_zip:
        import zipfile
        map_id = admin.map_id(str(map_zip))
        with zipfile.ZipFile(map_zip) as z:
            n_stores = z.read("stores.yaml").decode("utf-8").count("- name:")

    commands = [bot_command(seat, server, ticks, out, extra_py or [], tell_bots) for seat in seats]
    admin.cancel_running_games()
    body = {
        "name": f"arena {label} {time.strftime('%H:%M:%S')}",
        "tickIntervalMs": tick_ms, "playingTicks": ticks,
        "auctionRoundDurationSeconds": round_s, "startingBalance": starting_balance,
        "participatingTeamIds": [team_ids[s.team] for s in seats],
        "mapId": map_id, "auctionStrategy": auction_strategy,
        **(game_overrides or {}),
    }
    game_id = admin.init_game(body)
    admin.publish(game_id)
    (out / "game.json").write_text(json.dumps({"gameId": game_id, "request": body,
                                               "seats": [s.__dict__ | {"key": "<redacted>"} for s in seats]},
                                              indent=2))
    procs: list[tuple[Seat, subprocess.Popen, object]] = []
    try:
        for s, bc in zip(seats, commands):
            if bc is None:
                continue
            cmd, cwd = bc
            fh = open(out / f"{s.team.replace(' ', '_')}.log", "w", encoding="utf-8")
            p = subprocess.Popen(cmd, cwd=str(cwd), stdout=fh, stderr=subprocess.STDOUT)
            procs.append((s, p, fh))
        expected = {s.team for s, _, _ in procs}
        deadline = time.time() + connect_timeout_s
        while True:
            lobby = {t["name"]: t for t in admin.lobby()["teams"]}
            ready = {n for n in expected if lobby.get(n, {}).get("connected") and lobby[n].get("active")}
            if ready == expected:
                break
            dead = [s.team for s, p, _ in procs if p.poll() is not None]
            if dead or time.time() > deadline:
                raise SystemExit(f"bots not ready: missing={sorted(expected - ready)} dead={dead} (see {out})")
            time.sleep(0.25)
        # Like a real lobby: give bots time to sync clocks (sniper Date probes) before the auction.
        time.sleep(settle_s)
        t0 = time.time()
        admin.start_auction(game_id)
        timeout = n_stores * (round_s + 1) * 2 + ticks * tick_ms / 1000 * 2 + 60
        status = None
        exited_at: dict[str, float] = {}  # team -> seconds after auction start when its bot process ended
        while time.time() - t0 < timeout:
            status = admin.game_status(game_id)
            for st, p, _ in procs:  # a bot that dies mid-game: record when (crash forensics)
                if st.team not in exited_at and p.poll() is not None:
                    exited_at[st.team] = round(time.time() - t0, 1)
            if status["status"] in ("FINISHED", "CANCELLED"):
                break
            time.sleep(1.0)
        else:
            admin.cancel(game_id)
            raise SystemExit(f"match timed out after {timeout:.0f}s; cancelled (see {out})")
        for _, p, _ in procs:
            try:
                p.wait(timeout=20)
            except subprocess.TimeoutExpired:
                p.kill()
    finally:
        for _, p, fh in procs:
            if p.poll() is None:
                p.kill()
            fh.close()

    # Exit forensics: a bot that died during the game has exited_during_game=True; on Windows its exit
    # code tells why (3221225477 = 0xC0000005 access violation, 3221226505 = 0xC0000409 stack/heap
    # corruption, 3 = abort(), 1 = handled error); -9/1 after kill means it was still running at the end.
    game_end_s = round(time.time() - t0, 1)
    exit_info = {st.team: {"exit_code": p.returncode,
                           # exited on its own with a non-zero code (crash at any time, e.g. tick 1 of a
                           # short game), or exited early with 0: both mean the seat stopped playing
                           "exited_during_game": st.team in exited_at and (
                               p.returncode != 0 or exited_at[st.team] < game_end_s - 25),
                           "exit_after_s": exited_at.get(st.team)} for st, p, _ in procs}
    results = admin.results(game_id)
    (out / "results.json").write_text(json.dumps(results, indent=2))
    label_of = {s.team: s.spec for s in seats}
    standings = []
    for r in results.get("standings") or []:
        standings.append({"rank": r["rank"], "team": r["teamName"], "bot": label_of.get(r["teamName"], "?"),
                          "score": r["finalScore"], "balance": r["balance"], "revenue": r["totalRevenue"],
                          "inventoryValue": r["inventoryValue"], "contractValue": r["contractRefundValue"],
                          "stores": r["ownedStores"], **exit_info.get(r["teamName"], {})})
    summary = {"gameId": game_id, "status": status["status"] if status else None, "out": str(out),
               "elapsed_s": round(time.time() - t0, 1), "standings": standings}
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    if not quiet:
        print(f"game {game_id} {summary['status']} in {summary['elapsed_s']}s -> {out}")
        print(f"{'rank':>4} {'team':<14} {'bot':<28} {'score':>9} {'cash':>9} {'revenue':>8} {'inv':>6} {'ctr':>6} st")
        for r in standings:
            print(f"{r['rank']:>4} {r['team']:<14} {r['bot'][:28]:<28} {r['score']:>9} {r['balance']:>9} "
                  f"{r['revenue']:>8} {r['inventoryValue']:>6} {r['contractValue']:>6} {r['stores']}")
    return summary


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="arena.match")
    ap.add_argument("--bots", nargs="+", required=True)
    ap.add_argument("--server", default="http://127.0.0.1:8080")
    ap.add_argument("--ticks", type=int, default=50)
    ap.add_argument("--tick-ms", type=int, default=500)
    ap.add_argument("--round-s", type=int, default=2)
    ap.add_argument("--balance", type=int, default=100_000)
    ap.add_argument("--auction-strategy", default="SEQUENTIAL", choices=["SEQUENTIAL", "ZONE_PARALLEL"])
    ap.add_argument("--game-json", default="{}", help="extra GameInitRequest fields (JSON)")
    ap.add_argument("--label", default="match")
    ap.add_argument("--settle-s", type=float, default=6.0, help="lobby wait after all bots are ready")
    ap.add_argument("--tell-bots", action="store_true",
                    help="pass --playing-ticks to py bots (default: they must infer it, as in competition)")
    ap.add_argument("--map", help="map zip to upload/use, e.g. ../workflow/maps/final20-s1.zip "
                                  "(default: the server's Default map)")
    a = ap.parse_args(argv)
    run_match(a.bots, a.server, a.ticks, a.tick_ms, a.round_s, a.balance, a.auction_strategy,
              json.loads(a.game_json), a.label, tell_bots=a.tell_bots, settle_s=a.settle_s, map_zip=a.map)


if __name__ == "__main__":
    main()
