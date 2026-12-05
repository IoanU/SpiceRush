import csv, collections, sys
G = sys.argv[1]
rd = lambda f: list(csv.DictReader(open(f"{G}/db/{f}.csv")))
teams = {r["ID"]: r["NAME"] for r in rd("teams")}
stores = {r["ID"]: r for r in rd("stores")}
own = {r["ID"]: teams.get(r["OWNER_ID"]) for r in rd("stores")}
con = rd("contracts"); sales = rd("sales")
first_sale = {}
for s in sales:
    if int(s["ITEMS_SOLD"]) > 0: first_sale[s["STORE_ID"]] = min(first_sale.get(s["STORE_ID"], 10**9), int(s["TICK"]))
for team in ("Team D 1", "Team B 2"):
    tid = [k for k, v in teams.items() if v == team][0]
    cs = sorted([c for c in con if c["TEAM_ID"] == tid], key=lambda c: (int(c["SUBMITTED_TICK"]), int(c["ID"])))
    print(f"### {team}: {len(cs)} contracts")
    for st in sorted({c["STORE_ID"] for c in cs}):
        sc = [c for c in cs if c["STORE_ID"] == st]
        early = [c for c in sc if int(c["SUBMITTED_TICK"]) <= 25]
        print(f"  {stores[st]['NAME'][:24]:24s} shelf {stores[st]['SHELF_CAPACITY']} first sale tick {first_sale.get(st)} | first contracts (sub, start, dur, qty, price, cost, status):",
              [(int(c['SUBMITTED_TICK']), c['START_TICK'], int(c['DURATION_TICKS']), int(c['QUANTITY_PER_TICK']), int(c['OFFERED_PRICE']), int(c['QUANTITY_PER_TICK'])*int(c['OFFERED_PRICE'])*int(c['DURATION_TICKS']), c['STATUS']) for c in early[:6]])
    durs = collections.Counter(int(c["DURATION_TICKS"]) for c in cs); print("  durations", durs.most_common(6))
    spend = sum(int(c["QUANTITY_PER_TICK"]) * int(c["OFFERED_PRICE"]) * int(c["DURATION_TICKS"]) for c in cs); print("  total contract spend", spend)
