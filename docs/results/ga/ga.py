"""Genetic search over combinations of the solutions our bots already have, one gene per feature.

Every bot we own is auction_a1 / baseline with different switches. A genome picks ONE existing solution per
feature (store valuation, which stores to pursue, how far to climb, never-DNQ, pricing, supply, ...). The live-only
features (final-shot jump, shots per round, final floors, timing) cannot be measured in the sim and stay as in the
champion.

Fitness (paired, common random numbers): a 20-seat game, 4 SUBJECT seats + 16 rivals (3 champion, 2 value bidder,
4 baseline, 2 zoo aggressive, M1, M2, M3, M4 war, M4 snipe). The same game (map, hidden settings, seats, seed) is
played once with the genome in the 4 subject seats and once with the value bidder there (the reference);
fitness = mean over games of ln(genome's mean score / value bidder's mean score). exp(fitness) = "x the value
bidder" (geometric mean). Every generation plays NEW games; individuals that survive keep accumulating games.
Ascending live auction = the sim's cap auction (winner pays the runner-up's cap + 1), docs/results/bidding.

Run from bots/:  python ../docs/results/ga/ga.py [generations] [pop] [games_per_gen] [workers]
Writes docs/results/ga/ga_log.jsonl (one line per generation) and ga_final.json.
"""
import json, math, os, random, statistics, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from learn import compare, replay  # noqa: E402
from sim import engine  # noqa: E402

REPO = Path.cwd().parent
OUT = REPO / "docs" / "results" / "ga"
CHAMP = json.loads((REPO / "workflow" / "champion.json").read_text(encoding="utf-8"))
CAND = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (REPO / "workflow" / "candidates").glob("*.json")}

# ---------------------------------------------------------------- genes: feature -> {option: param overrides}
MYOPIC = {"price_discount_long": -1, "disc_max_rating": 0, "disc_min_rivals": 0, "disc_fill_guard": 0}
GENES = {
    # how much a store is worth to us
    "valuation": {
        "baseline": {"a1_enabled": False},                         # Python baseline formula (no overlap)
        "A1": {"a1_enabled": True, "a1_learned_p": False},          # champion: overlap + scarcity q
        "A1+learnedP": {"a1_enabled": True, "a1_learned_p": True},  # store-valuation research: learned P(sold)
        "A3 GBDT": {"a1_enabled": True, "_a3": True},               # M5: LightGBM valuation
    },
    "haircut": {"0.19": 0.1931735499366078, "0.3": 0.3, "0.5": 0.5},  # value x haircut (a1_/value_/a3_haircut)
    # which stores we go after
    "selection": {
        "all": {"select_top_mult": 0, "select_min_owned": 0, "bid_model": 0},
        "top x1.5": {"select_top_mult": 1.5, "select_min_owned": 1, "bid_model": 0},   # champion
        "top x3": {"select_top_mult": 3, "select_min_owned": 1, "bid_model": 0},
        "top x6": {"select_top_mult": 6, "select_min_owned": 1, "bid_model": 0},       # value bidder
        "M1 uniform": {"bid_model": 1, "select_top_mult": 1, "select_min_owned": 1, "stock_reserve_mult": 1.5},
        "M2 global": {"bid_model": 2, "select_top_mult": 1.5, "select_min_owned": 1, "stock_reserve_mult": 1.5},
        "M3 top2": {"bid_model": 3, "select_top_mult": 1.5, "select_min_owned": 1, "stock_reserve_mult": 1.5},
        "M4 live top3": {"bid_model": 4, "live_rival_lambda": 0.25, "live_top_k": 3, "select_top_mult": 1.5,
                         "select_min_owned": 1, "stock_reserve_mult": 1.5},
    },
    # how far we climb for a wanted store (bid models M1-M4 have their own caps and ignore this)
    "cap": {"value": {"cap_rel_gamma": 0}, "relative g1.5": {"cap_rel_gamma": 1.5},
            "relative g3": {"cap_rel_gamma": 3}},                                    # g3 = value bidder
    # never finish the auction with 0 stores
    "never_dnq": {
        "default 3 rounds": {"must_win_rounds_left": 3, "must_win_cap_frac": 0.6, "must_win_spread": False},
        "champion 6 rounds": {"must_win_rounds_left": 6, "must_win_cap_frac": 0.5907087906861901,
                              "must_win_spread": True},
        "early 10 rounds": {"must_win_rounds_left": 10, "must_win_cap_frac": 0.8, "must_win_spread": True},
    },
    "second_store_fallback": {"off": {"second_fallback_rounds": 0, "second_fallback_ratio": 0},
                              "last 8 rounds": {"second_fallback_rounds": 8, "second_fallback_ratio": 0},
                              "last 8 + dynamic 1.5 (matei)": {"second_fallback_rounds": 8, "second_fallback_ratio": 1.5}},
    # first store: only among the top-N by customer potential (matei / colleagues)
    "first_pick": {"off": {"first_pick_top": 0},
                   "top 8 by customers (matei)": {"first_pick_top": 8, "first_pick_fallback_rounds": 10},
                   "top 6 by customers (colleagues)": {"first_pick_top": 6, "first_pick_fallback_rounds": 10}},
    # a store nobody bids on that we would skip: take it for 200 (matei)
    "opportunistic_cap": {"off": {"opportunistic_cap": 0}, "200 (matei)": {"opportunistic_cap": 200}},
    # X23 rival-aware selection (the rival-aware final shot is live-only)
    "rival_aware_selection": {"off": {"rv_wait": False, "rv_rerank": False},
                              "wait (X23 #2)": {"rv_wait": True, "rv_rerank": False},
                              "re-rank (X23 #3)": {"rv_wait": False, "rv_rerank": True},
                              "wait + re-rank": {"rv_wait": True, "rv_rerank": True}},
    # what the bot assumes about the game length at the auction
    "game_length": {"fixed 500 (champion)": {"playing_ticks": 500, "prior_playing_ticks": 50},
                    "robust: prior 200, real length at tick 1 (X24 / matei)": {"playing_ticks": 0,
                                                                                "prior_playing_ticks": 200}},
    # cash kept to stock the store, in the valuation
    "working_capital": {"per store (champion)": {"a1_wc_flat": False},
                        "average store (colleagues)": {"a1_wc_flat": True}},
    # price on the shelf
    "pricing": {
        "myopic P1": MYOPIC,
        "guarded discount (champion)": {"price_discount_long": 5, "long_game_ticks": 250, "disc_max_rating": 4.5,
                                        "disc_min_rivals": 2, "disc_fill_guard": 1.0},
        "plain discount 4": {"price_discount_long": 4, "long_game_ticks": 250, "disc_max_rating": 0,
                             "disc_min_rivals": 0, "disc_fill_guard": 0},
        "P2 MPC": {**MYOPIC, "_strategy": "pricing_p2", "p2_enabled": True},
        "P3 RST": {**MYOPIC, "_strategy": "pricing_p3", "p3_enabled": True, "p3_thompson": False},
    },
    "hold_price_until_stock": {"off": {"hold_price_until_stock": False}, "on": {"hold_price_until_stock": True}},
    "demand_estimate": {"plain": {"est_censored_lb": False}, "censored lower bound": {"est_censored_lb": True}},
    "stock_buffer": {"0.1": {"stock_buffer_frac": 0.1}, "0.3": {"stock_buffer_frac": 0.29971277193888446},
                     "0.5": {"stock_buffer_frac": 0.5}},
    "cash_rescue": {"off": {"cash_shrink_qty": False}, "on": {"cash_shrink_qty": True}},
    "supply_S2": {"off": {"s2_min_margin": -1.0, "s2_frontload": False},
                  "front-load (champion)": {"s2_min_margin": -1.0, "s2_frontload": True},
                  "margin 10% + front-load": {"s2_min_margin": 0.1, "s2_frontload": True}},
}
NAMES = list(GENES)

# existing bots as genomes (the GA starts from what we have)
CHAMPION_G = {"valuation": "A1", "haircut": "0.19", "selection": "top x1.5", "cap": "value",
              "never_dnq": "champion 6 rounds", "second_store_fallback": "last 8 rounds",
              "pricing": "guarded discount (champion)", "hold_price_until_stock": "on",
              "demand_estimate": "censored lower bound", "stock_buffer": "0.3", "cash_rescue": "on",
              "supply_S2": "front-load (champion)", "first_pick": "off", "opportunistic_cap": "off",
              "rival_aware_selection": "off", "game_length": "fixed 500 (champion)",
              "working_capital": "per store (champion)"}
MATEI_G = {**CHAMPION_G, "second_store_fallback": "last 8 + dynamic 1.5 (matei)",
           "first_pick": "top 8 by customers (matei)", "opportunistic_cap": "200 (matei)",
           "game_length": "robust: prior 200, real length at tick 1 (X24 / matei)"}
SEEDS = {
    "champion matei": MATEI_G,
    "champion colleagues": {**MATEI_G, "first_pick": "top 6 by customers (colleagues)",
                            "working_capital": "average store (colleagues)"},
    "length robust (X24)": {**CHAMPION_G, "game_length": "robust: prior 200, real length at tick 1 (X24 / matei)"},
    "rival-aware selection (X23 #2+#3)": {**CHAMPION_G, "rival_aware_selection": "wait + re-rank"},
    "champion": CHAMPION_G,
    "value bidder": {**CHAMPION_G, "selection": "top x6", "cap": "relative g3"},
    "M1 uniform": {**CHAMPION_G, "selection": "M1 uniform"},
    "M2 global": {**CHAMPION_G, "selection": "M2 global"},
    "M3 top2": {**CHAMPION_G, "selection": "M3 top2"},
    "M4 live top3": {**CHAMPION_G, "selection": "M4 live top3"},
    "baseline": {"valuation": "baseline", "haircut": "0.5", "selection": "all", "cap": "value",
                 "never_dnq": "default 3 rounds", "second_store_fallback": "off", "pricing": "myopic P1",
                 "hold_price_until_stock": "off", "demand_estimate": "plain", "stock_buffer": "0.1",
                 "cash_rescue": "off", "supply_S2": "off", "first_pick": "off", "opportunistic_cap": "off",
                 "rival_aware_selection": "off", "game_length": "fixed 500 (champion)",
                 "working_capital": "per store (champion)"},
}


def repair(g):
    g = dict(g)
    if g["valuation"] == "A3 GBDT" and g["pricing"] in ("P2 MPC", "P3 RST"):
        g["valuation"] = "A1"  # one policy class: A3 cannot stack with P2 / P3
    if g["selection"].startswith("M"):
        g["cap"] = "value"     # bid models compute their own caps
    return g


def key(g):
    return tuple(g[n] for n in NAMES)


def spec(g):
    """genome -> sim policy {name, params}: the champion's params with every gene's overrides on top."""
    params = dict(CHAMP["params"])
    strategy = CHAMP["strategy"]
    a3 = False
    for n in NAMES:
        if n == "haircut":
            continue
        for k, v in GENES[n][g[n]].items():
            if k == "_strategy":
                strategy = v
            elif k == "_a3":
                a3 = True
            else:
                params[k] = v
    h = GENES["haircut"][g["haircut"]]
    params["a1_haircut"] = h
    params["value_haircut"] = h
    if a3:
        strategy = "auction_a3"
        params.update({"a3_enabled": True, "a3_haircut": h})
    return {"name": strategy, "params": params}


def describe(g):
    return {n: g[n] for n in NAMES}


# ---------------------------------------------------------------- field and games
RIVALS = ["champion"] * 2 + ["value_bidder"] * 2 + ["champion_matei"] * 2 + ["length_robust", "champion_colleagues"] + \
         ["baseline"] * 3 + ["zoo_aggressive"] + ["bid_uniform", "bid_global", "bid_top2", "bid_live3"]
SUBJECTS = 4
LENGTHS = [450, 500, 500, 550, 600]  # the announced 500 most often; bots that assume 500 pay for it elsewhere


def rival(label, T=500):
    return replay.spec_of(label, T)


# reference bot of every paired comparison (fitness, validation, tests): Value bidder ++ since 2026-12-05 (evening; before: Value bidder +)
# (team decision; it beats the value bidder x1.022 in the sim and carries the live jump). SPICE_REF_BOT overrides.
REF_BOT = os.environ.get("SPICE_REF_BOT", "value_bidder_plus_plus")
REF = rival(REF_BOT)


def play(args):
    """one game, the same field for every genome in `specs` (+ the reference): subject mean score per spec."""
    g, specs = args
    m = engine.eval_kernel({"op": "generate_map", "seed": g, "players": 20, "stores_per_player": 2})
    st = compare._settings(g)
    rng = random.Random(g)
    T = rng.choice(LENGTHS)
    st.update({"playing_ticks": T, "n_teams": 20, "auction": "SEQUENTIAL"})
    labels = RIVALS + ["SUBJECT"] * SUBJECTS
    rng.shuffle(labels)
    subj = [i for i, l in enumerate(labels) if l == "SUBJECT"]
    rivals = {l: rival(l, T) for l in set(RIVALS)}
    out = []
    for s in [REF] + specs:
        pols = [s if l == "SUBJECT" else rivals[l] for l in labels]
        r = engine.run_one({"map": m, "settings": st, "policies": pols, "seed": g})
        score = sum(r["scores"][i] for i in subj) / SUBJECTS
        zero = sum(r["stores_won"][i] == 0 for i in subj)
        ranks = sorted(range(20), key=lambda i: -r["scores"][i])
        rank = statistics.mean(ranks.index(i) + 1 for i in subj)
        out.append((score, zero, rank))
    return g, out


def evaluate(pool, genomes, games, workers):
    """genomes -> per genome list of (ln ratio vs reference, zero-store seats, mean rank) over `games`."""
    specs = [spec(g) for g in genomes]
    chunk = 6  # genomes per task: one map/settings build serves several runs
    tasks = [(g, specs[i:i + chunk], i) for g in games for i in range(0, len(specs), chunk)]
    res = {i: [] for i in range(len(genomes))}
    for (g, out), (_, _, i0) in zip(pool.map(play, [(g, s) for g, s, _ in tasks], chunksize=2), tasks):
        ref = out[0][0]
        for j, (score, zero, rank) in enumerate(out[1:]):
            lr = math.log(max(score, 1.0) / max(ref, 1.0))
            res[i0 + j].append((lr, zero, rank))
    return [res[i] for i in range(len(genomes))]


# ---------------------------------------------------------------- GA
def mutate(g, rng, rate):
    g = dict(g)
    for n in NAMES:
        if rng.random() < rate:
            g[n] = rng.choice([o for o in GENES[n] if o != g[n]])
    return repair(g)


def crossover(a, b, rng):
    return repair({n: (a if rng.random() < 0.5 else b)[n] for n in NAMES})


def fit(rows):
    return statistics.mean(r[0] for r in rows) if rows else -9.0


def low_priority():
    """below-normal CPU priority (inherited by the worker processes): live bots on this machine keep their timing."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k32.SetPriorityClass(k32.GetCurrentProcess(), 0x4000)  # BELOW_NORMAL, inherited by child processes
    else:
        import os
        os.nice(10)


def main():
    low_priority()
    gens = int(sys.argv[1]) if len(sys.argv) > 1 else 15
    pop_n = int(sys.argv[2]) if len(sys.argv) > 2 else 32
    games_n = int(sys.argv[3]) if len(sys.argv) > 3 else 300
    workers = int(sys.argv[4]) if len(sys.argv) > 4 else 14
    rng = random.Random(2026)
    hist = {}   # genome key -> accumulated rows
    first = {}  # genome key -> generation first seen
    names = {key(repair(g)): n for n, g in SEEDS.items()}
    pop = [repair(g) for g in SEEDS.values()]
    while len(pop) < pop_n:
        pop.append(mutate(rng.choice(pop[:len(SEEDS)]), rng, 0.35))
    log = (OUT / "ga_log.jsonl").open("w", encoding="utf-8")
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for gen in range(gens):
            t0 = time.time()
            uniq = list({key(g): g for g in pop}.values())
            games = list(range(5_000_000 + gen * 10_000, 5_000_000 + gen * 10_000 + games_n))
            for g, rows in zip(uniq, evaluate(pool, uniq, games, workers)):
                hist.setdefault(key(g), []).extend(rows)
                first.setdefault(key(g), gen)
            ranked = sorted(uniq, key=lambda g: -fit(hist[key(g)]))
            top = ranked[0]
            line = {"gen": gen, "secs": round(time.time() - t0), "unique": len(uniq),
                    "best": {"x_value_bidder": round(math.exp(fit(hist[key(top)])), 4), "games": len(hist[key(top)]),
                             "name": names.get(key(top)), "genome": describe(top)},
                    "seeds": {n: round(math.exp(fit(hist[key(repair(g))])), 4) for n, g in SEEDS.items()
                              if key(repair(g)) in hist},
                    "top5": [round(math.exp(fit(hist[key(g)])), 4) for g in ranked[:5]]}
            log.write(json.dumps(line) + "\n")
            log.flush()
            print(f"gen {gen:2d} {line['secs']:4d}s  best x{line['best']['x_value_bidder']:.3f} "
                  f"({line['best']['games']} games)  top5 {line['top5']}  seeds {line['seeds']}", flush=True)
            # next generation: elites + tournament children
            elite = ranked[:4]
            nxt = [dict(g) for g in elite]
            def pick():
                a, b, c = rng.sample(ranked, 3)
                return max((a, b, c), key=lambda g: fit(hist[key(g)]))
            while len(nxt) < pop_n:
                child = crossover(pick(), pick(), rng) if rng.random() < 0.8 else dict(pick())
                child = mutate(child, rng, 1.5 / len(NAMES))
                if key(child) not in {key(x) for x in nxt}:
                    nxt.append(child)
            pop = nxt
    log.close()
    scored = sorted(hist, key=lambda k: -fit(hist[k]))
    final = [{"x_value_bidder": round(math.exp(fit(hist[k])), 4), "games": len(hist[k]),
              "zero_store_seat_rate": round(sum(r[1] for r in hist[k]) / (SUBJECTS * len(hist[k])), 4),
              "mean_rank": round(statistics.mean(r[2] for r in hist[k]), 2), "name": names.get(k),
              "first_gen": first[k], "genome": dict(zip(NAMES, k))}
             for k in scored if len(hist[k]) >= 2 * games_n][:15]
    (OUT / "ga_final.json").write_text(json.dumps({"genes": {n: list(GENES[n]) for n in NAMES}, "seeds": SEEDS,
                                                   "top": final}, indent=1), encoding="utf-8")
    print(json.dumps(final[:5], indent=1))


if __name__ == "__main__":
    main()
