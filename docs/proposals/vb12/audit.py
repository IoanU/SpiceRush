"""Independent audit of VB-12 sweep games (does not reuse sweep.py's counting).
    python audit.py ARRIVALS_JSONL RUN_DIR [RUN_DIR ...]
Checks, per game: seat -> variant params; every logged bid (shots + probes) has a server arrival (proxy log, joined on
team) and every arrival from a seat is logged; probes never accepted and only 0 / <= high; server "late" answers agree
with the true arrival vs endsAt; every store won is explained by a logged accepted bid of that seat at that price;
measured RTTs vs the network the proxy drew.
"""
import glob, json, os, re, statistics, sys
from collections import Counter, defaultdict

LATE = ("ROUND_EXPIRED", "ROUND_CLOSED", "NO_OPEN_ROUND")


def variant(spec):
    if ":zoo_" in spec:
        return "zoo_aggressive"
    p = json.loads(spec.split(":", 2)[2])
    ins = (f" +insurance {p.get('snipe_insure_cap_frac', 0)}" if p.get("snipe_insure_full") and p.get("snipe_attempts", 1) >= 2
           else "")
    if not p.get("snipe_lead_model"):
        return ("Ioan VB-12 (split)" if p.get("supplier_split_frac") else "VB-11 timing") + ins
    return f"z{p['snipe_lead_z']} min{p['snipe_lead_min_ms']} max{p['snipe_lead_max_ms']}{ins}"


def main():
    arr_path, runs = sys.argv[1], sys.argv[2:]
    names, arrivals = {}, defaultdict(list)
    for line in open(arr_path, encoding="utf-8"):
        a = json.loads(line)
        if "map" in a:
            names.setdefault(a["map"], set()).add(a["teamName"])
        else:
            arrivals[a["team"]].append(a)
    bad_map = {h: n for h, n in names.items() if len(n) != 1}
    print(f"team map: {len(names)} hashes, ambiguous {len(bad_map)}")
    team_of = {h: next(iter(n)) for h, n in names.items() if len(n) == 1}
    problems = Counter()
    for run in runs:
        if not os.path.exists(os.path.join(run, "results.json")):
            print(f"(skipped, not finished: {os.path.basename(run)})")
            continue
        g = json.load(open(os.path.join(run, "game.json")))
        seat_var = {s["team"]: variant(s["spec"]) for s in g["seats"]}
        nm = os.path.join(run, "seat_names.json")
        if os.path.exists(nm):  # the sweep's own names (other players included)
            seat_var.update(json.load(open(nm)))
        res = json.load(open(os.path.join(run, "results.json")))
        owned = {r["teamName"]: r.get("ownedStores", 0) for r in res.get("standings", [])}
        ends, closed, rounds_seen = {}, {}, set()
        logs = {}
        for team in seat_var:
            L = []
            for f in glob.glob(os.path.join(run, team.replace(" ", "_"), "bot-*.jsonl")):
                for line in open(f, encoding="utf-8", errors="ignore"):
                    try:
                        j = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(j, dict):
                        continue
                    d = j.get("data")
                    if isinstance(d, dict) and "roundId" in d and "endsAtEpochMs" in d:
                        rid = d["roundId"]
                        rounds_seen.add(rid)
                        if rid in ends and abs(ends[rid] - d["endsAtEpochMs"]) > 2:  # 1 ms = rounding
                            problems["endsAt differs between teams/events"] += 1
                        ends[rid] = d["endsAtEpochMs"]
                        if d.get("status") == "CLOSED":
                            closed[rid] = (d.get("currentLeader"), d.get("currentHighBid"), d.get("winOutcome"))
                    L.append(j)
            logs[team] = L
        rmin, rmax = min(rounds_seen), max(rounds_seen)
        # arrivals of this game = rounds in this game
        game_arr = defaultdict(list)
        for h, A in arrivals.items():
            t = team_of.get(h)
            for a in A:
                if rmin <= (a.get("round") or -1) <= rmax:
                    game_arr[t].append(a)
        stats = defaultdict(Counter)
        margins = defaultdict(list)
        rtts = []
        for team, L in logs.items():
            v = seat_var[team]
            st = stats[v]
            st["seats"] += 1
            logged = Counter()
            for d in L:
                if d.get("what") != "snipe" or "amount" not in d:
                    continue
                logged[(d["round"], d["amount"])] += 1
                if d.get("probe"):
                    st["probes"] += 1
                    if d.get("status") == 200:
                        problems[f"PROBE ACCEPTED ({team})"] += 1
                    if d["amount"] != 0 and d.get("code") != "BID_TOO_LOW":
                        problems[f"probe amount {d['amount']} not rejected as too low ({team})"] += 1
                    continue
                if "to_deadline_ms" not in d:
                    continue
                st["shots"] += 1
                if "rtt_ms" in d and "error" not in d:
                    rtts.append(d["rtt_ms"])
                cands = [a for a in game_arr.get(team, []) if a["round"] == d["round"] and a["amount"] == d["amount"]]
                if "error" in d:
                    st["transport_error"] += 1  # no answer in time; it may still have reached the server (late)
                if not cands:
                    st["shot_without_arrival" if "error" not in d else "error_never_arrived"] += 1
                    continue
                a = min(cands, key=lambda x: abs(x["t_ms"] - d["sent_ms"]))
                m = ends[d["round"]] - a["t_ms"]
                margins[v].append(m)
                server_late = d.get("code") in LATE
                if m < 0:
                    st["late_truth"] += 1
                    c = closed.get(d["round"])
                    if c and c[0] != team and (c[1] or 0) < d["amount"]:
                        st["lost_to_timing"] += 1  # we would have won this store with the late bid
                if server_late and m >= 0:
                    problems[f"server said late but arrived {m:.0f} ms before close ({team} r{d['round']})"] += 1
                if m < 0 and not server_late and d.get("status") == 200:
                    problems[f"ACCEPTED although it arrived {-m:.0f} ms after close ({team} r{d['round']})"] += 1
                if d.get("status") == 200:
                    st["accepted"] += 1
            # unlogged bids: arrivals of this seat with no log line
            arr_c = Counter((a["round"], a["amount"]) for a in game_arr.get(team, []))
            for k, n in arr_c.items():
                if n > logged.get(k, 0):
                    problems[f"bid reached the server but is not in the bot log ({team} {k})"] += n - logged.get(k, 0)
            # wins explained
            won = [rid for rid, (leader, price, out) in closed.items() if leader == team and out == "HIGH_BIDDER"]
            first_seen = set()
            for d in L:
                if d.get("what") == "snipe" and "to_deadline_ms" in d and d["round"] not in first_seen:
                    first_seen.add(d["round"])
                    c = closed.get(d["round"])
                    if c and c[1]:
                        st["first_ratio_sum"] += d["amount"] / c[1]
                        st["first_n"] += 1
            for rid in won:
                price = closed[rid][1]
                st["paid"] += price or 0
                ok = any(d.get("round") == rid and d.get("amount") == price and d.get("status") == 200 for d in L)
                if not ok:
                    problems[f"store won in round {rid} at {price} without a logged accepted bid ({team})"] += 1
            if len(won) != owned.get(team, len(won)):
                problems[f"stores won by round results {len(won)} != results.json {owned.get(team)} ({team})"] += 1
            st["stores"] += len(won)
        print(f"\n== {os.path.basename(run)}: rounds {rmin}-{rmax} ({len(rounds_seen)}), median measured shot RTT "
              f"{statistics.median(rtts):.0f} ms (p90 {sorted(rtts)[int(.9 * len(rtts))]:.0f})")
        for v in sorted(stats):
            st = stats[v]
            M = sorted(margins[v])
            mm = f"{M[0]:.0f} / {statistics.median(M):.0f}" if M else "-"
            print(f"  {v:28} seats {st['seats']} shots {st['shots']:3} matched {len(M):3} no-arrival {st['shot_without_arrival']} "
                  f"err {st['transport_error']} | LATE(truth) {st['late_truth']} LOST-TO-TIMING {st['lost_to_timing']} | true margin min/med {mm} ms | "
                  f"accepted {st['accepted']} | stores {st['stores']} | price/store {st['paid'] / max(1, st['stores']):,.0f} | "
                  f"first bid/final {st['first_ratio_sum'] / max(1, st['first_n']):.2f} | probes {st['probes']}")
    print("\nPROBLEMS:" if problems else "\nPROBLEMS: none")
    for k, n in problems.most_common():
        print(f"  {n:4} x {k}")


if __name__ == "__main__":
    main()
