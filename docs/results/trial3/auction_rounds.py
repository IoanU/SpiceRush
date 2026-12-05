import csv, collections, datetime as dt, sys
G = sys.argv[1]
rd = lambda f: list(csv.DictReader(open(f"{G}/db/{f}.csv")))
teams = {r["ID"]: r["NAME"] for r in rd("teams")}; tid = {v: k for k, v in teams.items()}
stores = {r["ID"]: r for r in rd("stores")}
rounds = {r["ID"]: r for r in rd("auction_rounds")}
bids = collections.defaultdict(list)
for b in rd("auction_bids"): bids[b["ROUND_ID"]].append(b)
ts = lambda s: dt.datetime.fromisoformat(s)
order = sorted(rounds.values(), key=lambda r: ts(r["START_TIME"]))
for i, r in enumerate(order, 1):
    bs = sorted(bids[r["ID"]], key=lambda b: ts(b["TIMESTAMP"]))
    involved = {teams[b["TEAM_ID"]] for b in bs}
    if not ({"Team D 1", "Team B 2"} & involved) and teams.get(r["WINNER_TEAM_ID"]) not in ("Team D 1", "Team B 2"): continue
    end = ts(r["END_TIME"])
    print(f"round {i:2d} {stores[r['STORE_ID']]['NAME'][:26]:26s} shelf {stores[r['STORE_ID']]['SHELF_CAPACITY']:>4} winner {teams.get(r['WINNER_TEAM_ID'],'-'):10s} {r['WINNING_BID']:>7} | bidders {len(involved)} | " +
          " ".join(f"{teams[b['TEAM_ID']].replace('Team ','')}:{b['AMOUNT']}@{(end-ts(b['TIMESTAMP'])).total_seconds():.2f}s" for b in bs if teams[b['TEAM_ID']] in ('Team D 1','Team B 2') or b is bs[-1]))
