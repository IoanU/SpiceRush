"""Sim game -> Simulation Dashboard file (the dashboard's export format + a "replay" section), so a game played in
the C++ engine can be opened with "Import game" and watched like a live one: map, auction rounds with every bid,
standings, charts, log and the timeline (one frame per tick).

The game is re-played with trace = true (the engine is deterministic: same map, settings, policies and seed give
the same game as the untraced run used by the tests).

    uv run python -m learn.replay --league 3000000 --games 20 --out ../runs/sim-replays/league
    uv run python -m learn.replay --seed 3000017 --lineup champion,value_bidder,... --out DIR
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from learn import compare
from sim import engine

REPO = Path(__file__).resolve().parents[2]
TEAMS = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta", "Eta", "Theta", "Iota", "Kappa", "Lambda", "Mu", "Nu",
         "Xi", "Omicron", "Pi", "Rho", "Sigma", "Tau", "Upsilon"]
LEAGUE_POOL = ["champion", "value_bidder", "bid_uniform", "bid_global", "bid_top2", "bid_live3",
               "baseline", "zoo_aggressive", "zoo_passive", "zoo_undercut", "zoo_premium", "zoo_go", "zoo_random"]


def _champ():
    return json.loads((REPO / "workflow" / "champion.json").read_text(encoding="utf-8"))


def _cands():
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (REPO / "workflow" / "candidates").glob("*.json")}


def label_of(bot: str) -> str:
    """The dashboard's catalog label of a bot id."""
    if bot == "champion":
        return "Champion"
    if bot == "baseline":
        return "C++ baseline"
    if bot.startswith("zoo_"):
        return "Zoo " + bot[4:]
    c = _cands().get(bot)
    return c["label"] if c else bot


def spec_of(bot: str, T: int) -> dict:
    """The policy a bot id plays in the sim, as BotLauncher starts it: a candidate = the champion's params with the
    candidate file's on top, unless the file says "base": "none" (then only its own params, e.g. champion_matei)."""
    champ = _champ()
    if bot == "champion":
        return {"name": champ["strategy"], "params": champ["params"]}
    c = _cands().get(bot)
    if c:
        base = {} if c.get("base") == "none" else champ["params"]
        return {"name": c.get("strategy", champ["strategy"]), "params": {**base, **c["params"]}}
    if bot == "zoo_go":
        return {"name": bot}
    return {"name": bot, "params": {"playing_ticks": T}}


def build(map_spec: dict, settings: dict, lineup: list[str], seed: int, name: str, policies: list | None = None) -> dict:
    """Play one traced game and return it in the dashboard's import format."""
    T = settings["playing_ticks"]
    pols = policies or [spec_of(b, T) for b in lineup]
    r = engine.run_one({"map": map_spec, "settings": settings, "policies": pols, "seed": seed, "trace": True})
    n = len(lineup)
    teams = [f"Team {TEAMS[i]}" for i in range(n)]
    mname = f"sim-{seed}"
    sname = {s["id"]: f"{mname} Store {s['id']:02d}" for s in map_spec["stores"]}
    zname = {z["id"]: f"{mname} Zone {z['id']:02d}" for z in map_spec["zones"]}
    zones = [{"id": z["id"], "name": zname[z["id"]], "population": z["population"],
              "stores": [sname[s["id"]] for s in map_spec["stores"] if z["id"] in s["zones"]]} for z in map_spec["zones"]]
    stores = [{"id": s["id"], "name": sname[s["id"]], "shelfCapacity": s["shelf_capacity"],
               "zones": [zname[z] for z in s["zones"]]} for s in map_spec["stores"]]
    init_rating = settings.get("initial_rating", 3.0)
    log, seq = [], [0]

    def add(tick, phase, kind, text, team=None):
        seq[0] += 1
        log.append({"id": seq[0], "tick": tick, "phase": phase, "kind": kind, "team": team, "text": text})

    def short(t):
        return t.replace("Team ", "")

    def place(full):
        return full.replace(mname + " ", "")

    add(0, "LOBBY", "phase", f"Game created: {n} bots on {mname} (sim seed {seed})")
    add(0, "AUCTION", "phase", "Auction started")
    # auction rounds with every bid
    bids_by_order = {}
    for b in r.get("bids", []):
        bids_by_order.setdefault(b["order"], []).append(b)
    t0 = 1_700_000_000_000
    rounds = []
    owner = {}
    for a in sorted(r["auction"], key=lambda a: a["order"]):
        st = sname[a["store_id"]]
        ends = t0 + (a["order"] + 1) * 10_000
        bl = sorted(bids_by_order.get(a["order"], []), key=lambda b: -b["amount"])
        win = teams[a["winner"]] if a["winner"] is not None and a["winner"] >= 0 else None
        if win:
            owner[st] = win
        shelf = next(s["shelf_capacity"] for s in map_spec["stores"] if s["id"] == a["store_id"])
        add(0, "AUCTION", "auction", f"{place(st)} is up for auction (shelf {shelf:,})")
        for i, b in enumerate(reversed(bl)):
            add(0, "AUCTION", "auction", f"bids {b['amount']:,} for {place(st)}", teams[b["team"]])
        rounds.append({"roundId": a["order"] + 1, "storeName": st, "status": "CLOSED", "endsAt": ends, "winner": win,
                       "price": a["price"] if win else None, "outcome": "HIGH_BIDDER" if win else "NO_BIDS",
                       "bids": [{"team": teams[b["team"]], "amount": b["amount"], "at": ends - 500 - 20 * i}
                                for i, b in enumerate(bl)]})
        add(0, "AUCTION", "auction", f"{place(st)} sold to {short(win)} for {a['price']:,} ({len(bl)} bidder{'' if len(bl) == 1 else 's'})"
            if win else f"{place(st)}: no sale", win)
    add(0, "PLAYING", "phase", "Auction over, playing starts")
    # per tick: stores (owned stores shop every tick) and the leaderboard
    by_tick = {}
    for row in r.get("ticks", []):
        by_tick.setdefault(row["tick"], []).append(row)
    team_by_tick = {}
    for row in r.get("team_ticks", []):
        team_by_tick.setdefault(row["tick"], {})[row["team"]] = row
    cur = {s["name"]: {"owner": owner.get(s["name"]), "rating": init_rating, "inventory": 0, "prices": []} for s in stores}
    frames, history, prev_rev, prev_lead = [], [], None, None
    for t in range(1, T + 1):
        for row in by_tick.get(t, []):
            st = sname[row["store_id"]]
            c = cur[st]
            before = c["prices"][0] if c["prices"] else None
            if before is not None and before != row["price"]:
                add(t, "PLAYING", "price", f"{place(st)} price {before} → {row['price']}", c["owner"])
            inv_after = row["stock_before"] - row["sold"]
            if c["inventory"] > 0 and inv_after == 0:
                add(t, "PLAYING", "alert", f"{place(st)} ran out of stock", c["owner"])
            c.update(rating=row["rating_after"], inventory=inv_after, prices=[row["price"]])
        tt = team_by_tick.get(t, {})
        lb = [{"teamName": teams[i], "score": tt[i]["score"], "balance": tt[i]["cash"], "totalRevenue": tt[i]["revenue"]}
              for i in range(n) if i in tt]
        history.append({"tick": t, "teams": {x["teamName"]: {"score": x["score"], "balance": x["balance"],
                                                              "revenue": x["totalRevenue"]} for x in lb}})
        if prev_rev is not None:
            sales = sorted(((x["teamName"], x["totalRevenue"] - prev_rev.get(x["teamName"], 0)) for x in lb), key=lambda p: -p[1])
            sales = [p for p in sales if p[1] > 0]
            if sales:
                add(t, "PLAYING", "sales", "Sales: " + " · ".join(f"{short(a)} {d:,}" for a, d in sales[:6])
                    + (f" · {len(sales) - 6} more" if len(sales) > 6 else ""))
        lead = max(lb, key=lambda x: x["score"])["teamName"] if lb else None
        if lead and prev_lead and lead != prev_lead:
            add(t, "PLAYING", "sales", "takes the lead", lead)
        prev_lead, prev_rev = lead, {x["teamName"]: x["totalRevenue"] for x in lb}
        frames.append({"tick": t, "stores": {k: dict(v) for k, v in cur.items()}, "leaderboard": lb})
    order = sorted(range(n), key=lambda i: -r["scores"][i])
    last = team_by_tick.get(T, {})
    standings = [{"rank": k + 1, "teamId": i + 1, "teamName": teams[i], "active": True, "finalScore": r["scores"][i],
                  "balance": last.get(i, {}).get("cash"), "totalRevenue": last.get(i, {}).get("revenue"),
                  "ownedStores": r["stores_won"][i]} for k, i in enumerate(order)]
    win = standings[0]
    add(T, "FINISHED", "phase", f"Game over: {short(win['teamName'])} wins with {win['finalScore']:,}", win["teamName"])
    config = {"gameId": f"sim-{seed}", "gameName": name, "status": "FINISHED", "source": "sim",
              "startingBalance": settings.get("starting_balance", 100_000), "tickIntervalMs": 2000, "playingTicks": T,
              "auctionRoundDurationSeconds": 10, "currentTick": T, "mapName": mname,
              "participatingTeams": [{"teamId": i + 1, "name": teams[i], "active": True} for i in range(n)],
              "auctionMaxStoresPerTeam": settings.get("max_stores_per_team", 2),
              "demandPerCustomer": settings.get("demand_per_customer"), "demandElasticityK": settings.get("elasticity_k"),
              "contractCancelPenaltyPercent": settings.get("cancel_penalty_pct"), "initialRating": init_rating}
    results = {"game": config, "resultsAvailable": True, "standings": standings,
               "stores": [{"storeId": s["id"], "storeName": s["name"], "ownerTeamName": cur[s["name"]]["owner"],
                           "rating": cur[s["name"]]["rating"], "inventory": cur[s["name"]]["inventory"],
                           "prices": cur[s["name"]]["prices"]} for s in stores],
               "suppliers": [{"supplierId": k["id"], "pricePerUnit": k["price"], "capacityPerTick": k["capacity"]}
                             for k in map_spec["suppliers"]]}
    return {"exportedAt": None, "gameId": config["gameId"], "configuration": config, "officialResults": results,
            "bots": [{"team": teams[i], "bot": label_of(lineup[i]), "exitCode": 0} for i in range(n)],
            "observed": {"history": history, "auctionRounds": rounds, "log": log},
            "replay": {"zones": zones, "stores": stores, "frames": frames}}


def league_game(g: int) -> tuple[dict, dict, list[str]]:
    """Game g of learn/league.py / docs/results/bot-comparison (same lineup, map and settings)."""
    rng = random.Random(g)
    lineup = [rng.choice(LEAGUE_POOL) for _ in range(20)]
    m = engine.eval_kernel({"op": "generate_map", "seed": g, "players": 20, "stores_per_player": 2})
    st = compare._settings(g)
    st.update({"playing_ticks": 500, "n_teams": 20, "auction": "SEQUENTIAL"})
    return m, st, lineup


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--league", type=int, help="first league game seed (docs/results/bot-comparison: 3000000)")
    ap.add_argument("--games", type=int, default=10)
    ap.add_argument("--seed", type=int, help="one game: map + settings from this seed (20 players, 2 stores each)")
    ap.add_argument("--lineup", help="with --seed: comma-separated bot ids for the 20 seats")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    jobs = []
    if a.league is not None:
        jobs = [(g, *league_game(g), f"League game {g}") for g in range(a.league, a.league + a.games)]
    elif a.seed is not None and a.lineup:
        m = engine.eval_kernel({"op": "generate_map", "seed": a.seed, "players": 20, "stores_per_player": 2})
        st = compare._settings(a.seed)
        st.update({"playing_ticks": 500, "n_teams": 20, "auction": "SEQUENTIAL"})
        jobs = [(a.seed, m, st, a.lineup.split(","), f"Sim game {a.seed}")]
    for g, m, st, lineup, name in jobs:
        rep = build(m, st, lineup, g, name)
        path = a.out / f"sim-game-{g}.json"
        path.write_text(json.dumps(rep, separators=(",", ":")), encoding="utf-8")
        top = rep["officialResults"]["standings"][0]
        print(f"{path.name}: winner {top['teamName']} ({rep['bots'][top['teamId'] - 1]['bot']}) {top['finalScore']:,}")


if __name__ == "__main__":
    main()
