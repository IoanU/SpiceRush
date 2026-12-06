"""VB-12 timing sweep on the REAL server behind the random-latency proxy (every connection its own unknown latency).
Six timing variants share each 20-seat game (3 seats each + 2 zoo), seats shuffled per game, short PLAYING phase so the
auction dominates. Per variant: final shots, missed closes (ROUND_EXPIRED), skipped shots (never left), transport errors,
lead before the close, shots accepted on arrival, outposts won, score.
Run from SpiceRush/bots:  uv run python <path>/sweep.py SERVER GAMES ROUND_S REF  -> sweep_<label>.json + table
"""
import glob, json, os, random, statistics, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, os.getcwd())
from arena.match import run_match  # noqa: E402
from arena.evaluate import map_path  # noqa: E402
from arena.admin import Admin  # noqa: E402

HERE = Path(__file__).parent
WT = HERE.parents[2]  # the vb12 worktree (candidates, champion)
SERVER, GAMES, ROUND_S, REF = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
ARRIVALS = sys.argv[5]  # the proxy's bid-arrival log (ground truth)
PROXY_PORT = SERVER.rsplit(":", 1)[1]
VARIANT_FILTER = sys.argv[6].split(",") if len(sys.argv) > 6 else None

ch = json.loads((WT / "workflow/champion.json").read_text())["params"]
vb11 = {**ch, **json.loads((WT / "workflow/candidates/value_bidder_dnq.json").read_text())["params"]}
vb12 = {**ch, **json.loads((WT / "workflow/candidates/value_bidder_vb12.json").read_text())["params"]}
INSURE = {"snipe_attempts": 2, "snipe_insure_full": True}
ioan = {**ch, **json.loads((WT / "workflow/candidates/value_bidder_split.json").read_text())["params"]}
OTHERS = []  # other players filling the remaining seats (label -> spec)
if os.environ.get("SWEEP_SET") == "field":
    VARIANTS = {
        "Ioan VB-12 (split)": ioan,
        "X timing, no insurance": {**vb12, "snipe_attempts": 1, "snipe_insure_full": False},
        "X timing + insurance 0.5": {**vb12, **INSURE, "snipe_insure_cap_frac": 0.5},
        "X timing + insurance 1.0": {**vb12, **INSURE, "snipe_insure_cap_frac": 1.0},
    }
    OTHERS = ["value_bidder_dnq", "value_bidder_second", "value_bidder_afford", "value_bidder_plus_plus", "champion",
              "champion_matei", "zoo_aggressive", "zoo_undercut"]
elif os.environ.get("SWEEP_SET") == "insured2":
    VARIANTS = {
        "Ioan VB-12 (split)": ioan,
        "X timing, no insurance": {**vb12, "snipe_attempts": 1, "snipe_insure_full": False},
        "X timing + insurance 0": {**vb12, **INSURE, "snipe_insure_cap_frac": 0.0},
        "X timing + insurance 0.5": {**vb12, **INSURE, "snipe_insure_cap_frac": 0.5},
        "X timing + insurance 1.0": {**vb12, **INSURE, "snipe_insure_cap_frac": 1.0},
        "X z3.09 + insurance 0.5": {**vb12, **INSURE, "snipe_insure_cap_frac": 0.5, "snipe_lead_z": 3.09},
    }
elif os.environ.get("SWEEP_SET") == "insured":
    VARIANTS = {
        "VB-11 (old timing)": vb11,
        "VB-11 timing + insurance": {**vb11, **INSURE},
        "VB-12 z2.33 no insurance": {**vb12, "snipe_attempts": 1, "snipe_insure_full": False},
        "VB-12 z1.64 + insurance": {**vb12, **INSURE, "snipe_lead_z": 1.64},
        "VB-12 z2.33 + insurance": {**vb12, **INSURE},
        "VB-12 z3.09 + insurance": {**vb12, **INSURE, "snipe_lead_z": 3.09},
    }
else:
    vb12 = {**vb12, "snipe_attempts": 1, "snipe_insure_full": False}  # the first sweep: timing only
    VARIANTS = {
        "VB-11 (old timing)": vb11,
        "z1.0 min30": {**vb12, "snipe_lead_z": 1.0, "snipe_lead_min_ms": 30},
        "z1.64 min60": {**vb12, "snipe_lead_z": 1.64},
        "z2.33 min60 (VB-12)": vb12,
        "z3.09 min60": {**vb12, "snipe_lead_z": 3.09},
        "z2.33 min100 max600": {**vb12, "snipe_lead_min_ms": 100, "snipe_lead_max_ms": 600},
    }
def other_spec(label):
    if label.startswith("zoo_"):
        return f"cpp@{REF}:{label}"
    if label == "champion":
        p = ch
    else:
        c = json.loads((WT / f"workflow/candidates/{label}.json").read_text())
        p = {**({} if c.get("base") == "none" else ch), **c["params"]}
    return f"cpp@{REF}:auction_a1:" + json.dumps(p, separators=(",", ":"))


TICKS = int(os.environ.get("SWEEP_TICKS", "10"))
TAG = {k: f"cpp@{REF}:auction_a1:" + json.dumps(p, separators=(",", ":")) for k, p in VARIANTS.items()}


FIELDS = ("seats", "shots", "expired", "errors", "accepted", "stores", "score", "probes", "probe_accepted",
          "true_late", "matched", "mismatch")


def new_tot():
    return {**{f: 0 for f in FIELDS}, "lead": [], "true_margin": [], "skips": {}, "offset_err": []}


def load_arrivals():
    arr, names = {}, {}
    for line in open(ARRIVALS, encoding="utf-8"):
        try:
            a = json.loads(line)
        except ValueError:
            continue
        if "map" in a:
            names[a["map"]] = a["teamName"]
            continue
        arr.setdefault((a.get("round"), a.get("amount"), a.get("team")), []).append(a["t_ms"])
    # (round, amount, teamName) -> arrival times; a hash seen for two names would be a join error -> dropped
    out = {}
    for (rnd, amt, h), ts in arr.items():
        if h in names:
            out[(rnd, amt, names[h])] = ts
    return out


def stats_of(run_dir, team_kind, arrivals):
    out = {k: new_tot() for k in VARIANTS}
    res = json.load(open(os.path.join(run_dir, "results.json")))
    by_team = {r["teamName"]: r for r in (res.get("standings") or [])}
    ends = {}
    recs_by_team = {}
    for team in team_kind:
        recs = []
        for f in glob.glob(os.path.join(run_dir, team.replace(" ", "_"), "bot-*.jsonl")):
            for line in open(f, encoding="utf-8", errors="ignore"):
                try:
                    j = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(j, dict):
                    continue
                d = j.get("data")
                if isinstance(d, dict) and "endsAtEpochMs" in d and "roundId" in d:
                    ends[d["roundId"]] = d["endsAtEpochMs"]
                recs.append(j)
        recs_by_team[team] = recs
    for team, kind in team_kind.items():
        o = out[kind]
        o["seats"] += 1
        r = by_team.get(team, {})
        o["stores"] += r.get("ownedStores", 0)
        o["score"] += r.get("finalScore", 0)
        for d in recs_by_team[team]:
            if d.get("what") != "snipe":
                continue
            if d.get("probe"):
                o["probes"] += 1
                o["probe_accepted"] += d.get("status") == 200  # must stay 0
            elif d.get("skipped_shot"):
                w = d.get("why", "?")
                o["skips"][w] = o["skips"].get(w, 0) + 1
            elif "to_deadline_ms" in d:
                o["shots"] += 1
                o["lead"].append(d["to_deadline_ms"])
                o["accepted"] += d.get("status") == 200
                exp = d.get("code") in ("ROUND_EXPIRED", "ROUND_CLOSED", "NO_OPEN_ROUND")
                o["expired"] += exp
                o["errors"] += "error" in d
                o["offset_err"].append(d.get("offset_ms", 0))  # truth is 0: bot, proxy and server share one clock
                ts = arrivals.get((d.get("round"), d.get("amount"), team))
                if ts and d.get("round") in ends:
                    # the arrival closest after our send instant (same round+amount from another team is rare)
                    t = min(ts, key=lambda x: abs(x - d["sent_ms"]))  # same team, round and amount: retries only
                    m = ends[d["round"]] - t
                    o["matched"] += 1
                    o["true_margin"].append(m)
                    o["true_late"] += m < 0
                    # log vs truth: the server said "expired" although the bid arrived in time = a real inconsistency.
                    # (late + too low answers BID_TOO_LOW: the server checks the amount first -> not a mismatch)
                    o["mismatch"] += exp and m >= 0
    return out


def main():
    maps = ["final20-s1", "final20-s2", "final20-s3", "final20-s4"]
    total = {k: new_tot() for k in VARIANTS}
    nets = []
    for g in range(GAMES):
        names = [k for k in VARIANTS if not VARIANT_FILTER or any(f in k for f in VARIANT_FILTER)]
        per = (20 - len(OTHERS)) // len(names) if OTHERS else 18 // len(names)
        seats = [k for k in names for _ in range(per)] + list(OTHERS)
        rng = random.Random(9000 + g)
        rng.shuffle(seats)
        adm = Admin("http://127.0.0.1:8089")  # a game left open by an aborted run (also CREATED) blocks init
        for og in adm.games():
            if og.get("status") in ("CREATED", "AUCTION", "PLAYING"):
                adm.cancel(int(og["gameId"]))
        # a fresh proxy per game: one random network for every team (seed per game), arrivals appended to ARRIVALS
        proxy = subprocess.Popen([sys.executable, "-u", str(HERE / "latency_proxy.py"), PROXY_PORT, "8089", "shared",
                                  str(7000 + g), ARRIVALS], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        time.sleep(1.5)
        if proxy.poll() is not None:  # it could not bind the port (e.g. a stale proxy is still there): never test through another network
            raise SystemExit(f"latency proxy did not start: {proxy.communicate()[0][-300:]}")
        try:
            specs = [TAG[k] if k in TAG else other_spec(k) for k in seats] + ["cpp@" + REF + ":zoo_aggressive"] * (20 - len(seats))
            s = run_match(specs, server=SERVER, ticks=TICKS, tick_ms=500, round_s=ROUND_S, auction_strategy="SEQUENTIAL",
                          game_overrides={"auctionMaxStoresPerTeam": 2}, label=f"vb12-sweep-g{g}", quiet=True, connect_timeout_s=180,
                          map_zip=map_path(maps[g % 4]))
        finally:
            # also when the game fails; the whole tree: on Windows the venv python.exe is a launcher with a child interpreter
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proxy.pid)], capture_output=True)
        try:
            net = [ln.strip() for ln in proxy.communicate(timeout=5)[0].splitlines() if ln.startswith("team")]
        except subprocess.TimeoutExpired:
            proxy.kill()
            net = []
        nets.append(net[0] if net else "?")
        run_dir = s["out"]
        # seat -> bot name for audit.py (other players included)
        recs0 = json.load(open(os.path.join(run_dir, "game.json")))["seats"]
        json.dump({r["team"]: seats[int(str(r["label"]).split(":", 1)[0])] if int(str(r["label"]).split(":", 1)[0]) < len(seats)
                   else "zoo_aggressive" for r in recs0}, open(os.path.join(run_dir, "seat_names.json"), "w"), indent=1)
        # team -> variant: seat i of game.json carries spec i (label "i:spec"), the specs list is in seat order
        seat_recs = json.load(open(os.path.join(run_dir, "game.json")))["seats"]
        team_kind = {}
        for rec in seat_recs:
            i = int(str(rec["label"]).split(":", 1)[0])
            if i < len(seats) and seats[i] in VARIANTS:
                team_kind[rec["team"]] = seats[i]
        part = stats_of(run_dir, team_kind, load_arrivals())
        for k, v in part.items():
            for f in FIELDS:
                total[k][f] += v[f]
            for f in ("lead", "true_margin", "offset_err"):
                total[k][f] += v[f]
            for w, n in v["skips"].items():
                total[k]["skips"][w] = total[k]["skips"].get(w, 0) + n
        print(f"game {g + 1}/{GAMES} done ({run_dir})", flush=True)
    rows = []
    for k, t in total.items():
        def q(xs, p):
            xs = sorted(xs)
            return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else float("nan")
        rows.append({"variant": k, **{f: t[f] for f in FIELDS}, "skips": t["skips"],
                     "lead_p10": q(t["lead"], 0.1), "lead_med": q(t["lead"], 0.5),
                     "true_margin_min": q(t["true_margin"], 0.0), "true_margin_p01": q(t["true_margin"], 0.01),
                     "true_margin_p10": q(t["true_margin"], 0.1), "true_margin_med": q(t["true_margin"], 0.5),
                     "offset_err_med": q(t["offset_err"], 0.5)})
    tag = os.environ.get("SWEEP_TAG", f"r{ROUND_S}")
    print("networks per game:", *nets, sep="\n  ")
    (HERE / f"sweep_{tag}.json").write_text(json.dumps(rows, indent=1))
    print(f"\n{'variant':22} seats shots | missed: late(truth) expired(log) err timing-skip busy late_send | late_want repeat"
          f" | accepted | TRUE margin min/p1/p10/med ms | believed lead med | clock err med | outposts/seat score/seat | probes(acc) | log=truth")
    for r in rows:
        sk = r["skips"]
        print(f"{r['variant']:22} {r['seats']:5} {r['shots']:5} | {r['true_late']:3} {r['expired']:3} {r['errors']:3} "
              f"{sk.get('timing', 0):3} {sk.get('busy', 0):3} {sk.get('late_send', 0):3} | {sk.get('late_want', 0):3} {sk.get('repeat', 0):3}"
              f" | {r['accepted'] / max(1, r['shots']):5.0%} | {r['true_margin_min']:.0f}/{r['true_margin_p01']:.0f}/"
              f"{r['true_margin_p10']:.0f}/{r['true_margin_med']:.0f} ({r['matched']}/{r['shots']} matched) | {r['lead_med']:.0f}"
              f" | {r['offset_err_med']:.0f} | {r['stores'] / max(1, r['seats']):.2f} {r['score'] / max(1, r['seats']):,.0f}"
              f" | {r['probes']}({r['probe_accepted']}) | {'OK' if r['mismatch'] == 0 else str(r['mismatch']) + ' MISMATCH'}")


if __name__ == "__main__":
    main()
