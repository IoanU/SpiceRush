import csv, collections, datetime as dt, sys
ts = lambda s: dt.datetime.fromisoformat(s)
ME = "Team D 1"
for G in sys.argv[1:]:
    rd = lambda f: list(csv.DictReader(open(f"{G}/db/{f}.csv")))
    teams = {r["ID"]: r["NAME"] for r in rd("teams")}
    rounds = {r["ID"]: r for r in rd("auction_rounds")}
    bids = collections.defaultdict(list)
    for b in rd("auction_bids"):
        if teams[b["TEAM_ID"]] != ME: bids[b["ROUND_ID"]].append(b)
    rows = [[((ts(r["END_TIME"]) - ts(b["TIMESTAMP"])).total_seconds(), int(b["AMOUNT"])) for b in bids[rid]] for rid, r in rounds.items()]
    out = []
    for shot in (1.2, 0.8, 0.4):
        quiet = [r for r in rows if not any(t > shot for t, _ in r)]
        late = sorted(max(a for _, a in r) for r in quiet if r)
        out.append(f"T-{shot}s: quiet {len(quiet)}, rival later {len(late)} ({len(late)/max(1,len(quiet)):.0%}) amounts {late}")
    print(G.split('/')[1][:30], len(rows), "rounds\n  " + "\n  ".join(out))
