"""Data for the dashboard's /map page: the strategy journey and a head-to-head game replay.

Every number is read from the repo at request time (reports, loop results, champion.json, status lines);
nothing here is typed in by hand. `reader(path) -> str` reads a repo file (dashboard: origin/main first,
then the working copy); `lister(dir) -> [paths]` lists a folder the same way.

    journey(reader, lister)                -> /api/journey
    compare(seed, ticks, node, reader, ..) -> /api/compare   (two engine games, same seed: champion vs node)
"""

from __future__ import annotations

import json
import random
import re
import statistics
import sys
from pathlib import Path
from typing import Callable

REPO = Path(__file__).resolve().parents[1]
Reader = Callable[[str], str]
Lister = Callable[[str], list]

# The journey: which files describe each step. Titles and one-line plain explanations are prose; every
# number, parameter and verdict comes from the files named here.
STEPS = [
    {"key": "baseline", "title": "Baseline bot", "plain": "Our first Python bot: fixed rules, no auction model.",
     "params_from": ("report_champion", "workflow/reports", r"^C001-.*\.json$")},
    {"key": "C001", "title": "Hold the price until stock arrives", "plain": "Do not cut prices on an empty shelf (protects the rating).",
     "report": ("workflow/reports", r"^C001-.*\.json$")},
    {"key": "A", "title": "Combo A: C++ bot with the auction model", "plain": "Values every outpost before bidding, keeps cash for supplies; chosen by the team as champion.",
     "report": ("docs/results/referee", r"^comboA-.*\.json$"), "sim": ("A", "baseline")},
    {"key": "A+", "title": "A+ : long-game discount + supplier premium", "plain": "Price a little lower in long games to build rating; pay a small premium to jump supplier queues.",
     "params_file": "docs/results/LOOP/a_plus.json", "report": ("workflow/reports", r"^Aplus-vs-A-.*\.json$"),
     "sim": ("Aplus", "A"), "fresh": "A+"},
    {"key": "A+2", "title": "A+2 : stronger discount from 250 ticks", "plain": "Same idea, tuned: discount 5 starting at 250 ticks, premium cap 6.",
     "params_file": "docs/results/LOOP2/a_plus2.json", "report": ("workflow/reports", r"^Aplus2-vs-A-fixed-.*\.json$"),
     "sim": ("Aplus2", "A"), "fresh": "A+2"},
    {"key": "Adisc", "title": "A + discount only", "plain": "Champion A plus only the long-game discount: identical to A below 250 ticks.",
     "report": ("workflow/reports", r"^Adisc-vs-A-.*\.json$")},
]

# plain meaning of the parameters that appear in the journey (prose only)
PARAM_TEXT = {
    "hold_price_until_stock": "keep the price until the first delivery",
    "price_discount_long": "price discount (credits) in long games",
    "long_game_ticks": "game length from which the long-game discount applies",
    "max_supplier_premium": "max extra paid per unit to win supplier capacity",
    "a1_haircut": "safety margin on the outpost value when bidding",
    "a1_wc_cycles": "working capital kept per outpost (contract cycles)",
    "reserve_cash": "cash kept back after the auction",
    "must_win_cap_frac": "max share of cash for a must-win outpost",
    "must_win_rounds_left": "rounds left when an outpost becomes must-win",
    "must_win_spread": "spread must-win bids across outposts",
    "s2_frontload": "order more supplies early",
    "s2_min_margin": "minimum margin to sign a supplier contract",
    "stock_buffer_frac": "extra stock kept on the shelf",
    "cash_shrink_qty": "shrink orders when cash is short",
}
LONG_ONLY = {"price_discount_long", "long_game_ticks", "price_discount_long_frac"}


def _json(reader: Reader, path: str):
    txt = reader(path)
    return json.loads(txt) if txt else None


def _latest(lister: Lister, folder: str, pattern: str) -> str | None:
    rx = re.compile(pattern)
    hits = sorted(p for p in lister(folder) if rx.match(Path(p).name))
    return hits[-1] if hits else None


def spec_params(spec: str) -> tuple[str, str, dict]:
    """'runtime@ref:strategy[:{json}]' -> (runtime, strategy, params)"""
    head, _, rest = spec.partition(":")
    strategy, _, pj = rest.partition(":")
    return head.split("@")[0], strategy, (json.loads(pj) if pj else {})


def diff(old: dict, new: dict) -> list[dict]:
    out = []
    for k in sorted(set(old) | set(new)):
        if old.get(k) != new.get(k):
            out.append({"param": k, "old": old.get(k), "new": new.get(k), "text": PARAM_TEXT.get(k, "")})
    return out


def boot_ratio_ci(cand: list, champ: list, reps: int = 4000, seed: int = 0) -> list[float]:
    """95% bootstrap CI of median(cand)/median(champ), seats resampled independently (seats in one game
    are correlated, so the true interval is wider)."""
    rng = random.Random(seed)
    rs = []
    for _ in range(reps):
        a = statistics.median(rng.choices(cand, k=len(cand)))
        b = statistics.median(rng.choices(champ, k=len(champ)))
        if b > 0:
            rs.append(a / b)
    rs.sort()
    return [round(rs[int(0.025 * len(rs))], 4), round(rs[int(0.975 * len(rs)) - 1], 4)] if rs else [None, None]


def scenario_ticks(reader: Reader, lister: Lister) -> dict:
    out = {}
    for p in lister("docs/results/referee"):
        if Path(p).name.startswith("scenarios") and p.endswith(".json"):
            for s in _json(reader, p) or []:
                if isinstance(s, dict) and "name" in s and "ticks" in s:
                    out[s["name"]] = s["ticks"]
    return out


def default_long_game_ticks(reader: Reader) -> int | None:
    m = re.search(r"int\s+long_game_ticks\s*=\s*(\d+)", reader("engine/policies/baseline.hpp"))
    return int(m.group(1)) if m else None


def referee(reader: Reader, path: str, ticks_of: dict, prev_params: dict, params: dict, lgt_default) -> dict:
    d = _json(reader, path)
    sc = []
    changed = {x["param"] for x in diff(prev_params, params)}
    lgt = params.get("long_game_ticks", lgt_default)
    for name, s in d["scenarios"].items():
        mc, mh = statistics.median(s["cand"]), statistics.median(s["champ"])
        t = ticks_of.get(name)
        if t is None:
            m = re.search(r"(\d+)$", name)
            t = int(m.group(1)) if m else None
        same = bool(changed) and changed <= LONG_ONLY and t is not None and lgt is not None and t * 1.2 < lgt
        sc.append({"name": name, "ticks": t, "seats": len(s["cand"]), "cand_median": mc, "champ_median": mh,
                   "ratio": mc / mh if mh else None, "ci": boot_ratio_ci(s["cand"], s["champ"]),
                   "errors": [s.get("cand_err", 0), s.get("champ_err", 0)], "zero": [s.get("cand_zero", 0), s.get("champ_zero", 0)],
                   "identical_code_path": same})
    return {"file": path, "decision": d.get("decision"), "reasons": d.get("reasons", []), "gain": d.get("gain"),
            "games_per_scenario": d.get("games_per_scenario"), "rule": d.get("rule"), "scenarios": sc}


def loop4_sim(reader: Reader, cand: str, ref: str) -> list[dict]:
    out = []
    for ln in reader("docs/results/LOOP4/hypotheses.jsonl").splitlines():
        if not ln.strip():
            continue
        r = json.loads(ln)
        if r.get("cand") == cand and r.get("ref") == ref and r.get("kind") in ("robust", "rivals"):
            out.append({"field": r["field"], "median": r["median"], "ci": r["ci"], "games": r.get("games"),
                        "gate": r.get("gate"), "kind": r["kind"]})
    return out


FRESH = re.compile(r"(A\+2?) x(\d+\.\d+) \[(\d+\.\d+),\s*(\d+\.\d+)\]")


def fresh_checks(reader: Reader) -> dict:
    """The independent fresh-seed check (status line 'B10-verified on fresh seeds ...')."""
    for name in ("X",):
        for ln in reader(f"team/status/{name}.md").splitlines():
            if "fresh seeds" in ln and "B10-verified" in ln:
                head = ln.split("Monte Carlo")[0]
                vals = {m.group(1): {"median": float(m.group(2)), "ci": [float(m.group(3)), float(m.group(4))]}
                        for m in FRESH.finditer(head)}
                seeds = re.search(r"fresh seeds \(([^)]*)\)", ln)
                return {"line": ln.strip(), "source": f"team/status/{name}.md", "what": seeds.group(1) if seeds else "", "vs_A_500": vals}
    return {}


def ideas(reader: Reader) -> dict:
    rounds = []
    # round 1 (LOOP): paired median ratio, verdict text
    r1 = []
    for ln in reader("docs/results/LOOP/hypotheses.jsonl").splitlines():
        if not ln.strip():
            continue
        r = json.loads(ln)
        if "paired" not in r:
            continue
        v = str(r.get("verdict", ""))
        r1.append({"id": r["id"], "change": r.get("param") or r.get("params"), "ratio": r["paired"], "ci": None,
                   "kept": v.upper().startswith("ACCEPT"), "why": v})
    rounds.append({"name": "Round 1", "file": "docs/results/LOOP/hypotheses.jsonl", "base": "A",
                   "measure": "paired median ratio vs the base (no CI in round 1)", "items": r1})
    for name, f, base in (("Round 2", "docs/results/LOOP2/hypotheses.jsonl", "A+"),
                          ("Round 3", "docs/results/LOOP3/hypotheses.jsonl", "A+2")):
        rows = [json.loads(x) for x in reader(f).splitlines() if x.strip()]
        # adopted = the final-stage winner with the largest change; an idea is "kept" if it passed a gate
        # (tune or validate) and its change is part of the adopted change
        finals = [r for r in rows if r.get("stage") == "final" and r.get("gate_accept")]
        adopted = max(finals, key=lambda r: len(r.get("params_diff") or {}), default=None)
        ad = (adopted or {}).get("params_diff") or {}
        passed = {r["variant"] for r in rows if r.get("stage") in ("tune", "validate") and r.get("gate_accept")}
        items = []
        for r in rows:
            if r.get("stage") == "tune" and r.get("field") == "a500":
                pdf = r.get("params_diff") or {}
                kept = bool(ad) and r["variant"] in passed and all(ad.get(k) == v for k, v in pdf.items())
                items.append({"id": r["variant"], "change": pdf, "ratio": r["gate_median_ratio"], "ci": r.get("gate_ci"),
                              "kept": kept, "why": ("part of the kept change " + (adopted or {}).get("variant", "")) if kept
                              else ("; ".join(r.get("gate_reasons") or []) or "passed the first check, lost on fresh games")})
        rounds.append({"name": name, "file": f, "base": base, "measure": "median per-game ratio vs the base, 95% CI (1,000 games, 500 ticks)",
                       "adopted": (adopted or {}).get("variant"), "items": items})
    rows = [json.loads(x) for x in reader("docs/results/LOOP4/hypotheses.jsonl").splitlines() if x.strip()]
    rounds.append({"name": "Round 4", "file": "docs/results/LOOP4/hypotheses.jsonl", "base": "A+2",
                   "measure": "median per-game ratio vs the base, 95% CI (1,000 games, 500 ticks, mixed auction style)",
                   "items": [{"id": r["cand"], "change": None, "ratio": r["median"], "ci": r["ci"], "kept": bool(r.get("gate")),
                              "why": "passed the gate" if r.get("gate") else "95% CI not above 1 / gain < 1.5%"}
                             for r in rows if r.get("kind") == "tune"]})
    n = sum(len(r["items"]) for r in rounds)
    kept = sum(1 for r in rounds for i in r["items"] if i["kept"])
    trials = sum(1 for x in reader("team/hypotheses.jsonl").splitlines() if x.strip())
    return {"rounds": rounds, "tried": n, "kept": kept, "rejected": n - kept, "tuning_trials": trials}


def journey(reader: Reader, lister: Lister) -> dict:
    champ = _json(reader, "workflow/champion.json") or {}
    ticks_of = scenario_ticks(reader, lister)
    lgt_default = default_long_game_ticks(reader)
    fresh = fresh_checks(reader)
    nodes, prev = [], {}
    for st in STEPS:
        node = {k: st[k] for k in ("key", "title", "plain")}
        params, ref_params, rep = {}, {}, None
        if "params_from" in st:
            p = _latest(lister, st["params_from"][1], st["params_from"][2])
            if p:
                _, strat, params = spec_params(_json(reader, p)["champion"])
                node["strategy"] = strat
                node["source"] = p
        if "report" in st:
            rep = _latest(lister, *st["report"])
            if rep:
                d = _json(reader, rep)
                _, strat, params = spec_params(d["candidate"])
                _, rstrat, ref_params = spec_params(d["champion"])
                node["strategy"], node["ref_strategy"] = strat, rstrat
        if "params_file" in st:  # the loop's result file; the referee report (what was really played) wins
            pf = _json(reader, st["params_file"])
            if pf:
                node["params_file"] = st["params_file"]
                if not rep:
                    params = pf["params"]
        node["params"] = params
        base = ref_params if rep else prev
        node["changes"] = diff(base, params)
        if rep and node.get("strategy") != node.get("ref_strategy"):
            node["changes"].insert(0, {"param": "strategy", "old": node["ref_strategy"], "new": node["strategy"], "text": "decision logic"})
        if rep:
            node["referee"] = referee(reader, rep, ticks_of, ref_params, params, lgt_default)
        if "sim" in st:
            node["sim"] = {"vs": st["sim"][1], "rows": loop4_sim(reader, *st["sim"]), "file": "docs/results/LOOP4/hypotheses.jsonl"}
        if st.get("fresh") and fresh.get("vs_A_500", {}).get(st["fresh"]):
            node["fresh"] = {**fresh["vs_A_500"][st["fresh"]], "source": fresh["source"], "what": fresh["what"]}
        node["is_champion"] = bool(params) and params == champ.get("params")
        nodes.append(node)
        prev = params
    return {"nodes": nodes, "champion": {"strategy": champ.get("strategy"), "runtime": champ.get("runtime"),
                                         "history": champ.get("history", [])},
            "ideas": ideas(reader), "long_game_ticks_default": lgt_default}


# ------------------------------------------------------------------ head-to-head replay
N_TEAMS = 8


def _setup(step: str, reader: Reader, lister: Lister):
    sys.path.insert(0, str(REPO / "bots"))
    from sim import engine as E  # noqa: E402

    champ = _json(reader, "workflow/champion.json") or {}
    node = next((n for n in journey(reader, lister)["nodes"] if n["key"] == step), None)
    if node is None:
        raise ValueError(f"unknown step {step}")
    opp = _json(reader, "workflow/opponents.json") or {}
    rivals = [{"name": "baseline", "params": r["params"], "label": r["name"]} for r in opp.get("research", [])]
    rivals += [{"name": z, "params": {}, "label": z} for z in opp.get("zoo", [])]
    seats = rivals[: N_TEAMS - 1]
    while len(seats) < N_TEAMS - 1:
        seats.append({"name": "baseline", "params": {}, "label": "baseline"})
    versions = (("champion", champ.get("strategy"), champ.get("params", {})),
                ("candidate", node.get("strategy") or champ.get("strategy"), node["params"]))
    return E, node, seats, versions


def _play(E, seed: int, ticks: int, strat: str, params: dict, seats: list, trace: bool) -> dict:
    pols = [{"name": strat, "params": params}] + [{"name": s["name"], "params": s["params"]} for s in seats]
    return E.run_one({"map": "default", "settings": {"playing_ticks": ticks, "n_teams": N_TEAMS}, "seed": seed,
                      "trace": trace, "policies": pols})


def compare(seed: int, ticks: int, step: str, reader: Reader, lister: Lister) -> dict:
    """Same seed, same rivals, two games: seat 0 = current champion, then seat 0 = the chosen journey step."""
    E, node, seats, versions = _setup(step, reader, lister)
    games = {}
    for tag, strat, params in versions:
        r = _play(E, seed, ticks, strat, params, seats, True)
        games[tag] = {
            "scores": r["scores"], "store_profit": r["store_profit"],
            "auction": [[a["store_index"], a["winner"], a["price"]] for a in r["auction"]],
            # [tick, store_index, team, price, sold, rating_after, customers, willing]
            "rows": [[x["tick"], x["store_index"], x["team"], x["price"], x["sold"], x["rating_after"], x["customers"], x["willing"]]
                     for x in r.get("ticks", [])],
            "team_ticks": [[x["tick"], x["team"], x["score"]] for x in r.get("team_ticks", [])]}
    return {"map": E.eval_kernel({"op": "default_map"}), "seed": seed, "ticks": ticks,
            "node": {k: node[k] for k in ("key", "title", "changes")}, "seats": ["ours"] + [s["label"] for s in seats], "games": games}


def compare_many(seed0: int, n: int, ticks: int, step: str, reader: Reader, lister: Lister) -> dict:
    """n seeds, paired: our seat's score with the champion vs with the step (rivals and seeds identical)."""
    E, node, seats, versions = _setup(step, reader, lister)
    rows = []
    for sd in range(seed0, seed0 + n):
        sc = {tag: _play(E, sd, ticks, strat, params, seats, False)["scores"][0] for tag, strat, params in versions}
        rows.append({"seed": sd, **sc, "ratio": sc["candidate"] / sc["champion"] if sc["champion"] > 0 else None})
    rs = [r["ratio"] for r in rows if r["ratio"] is not None]
    rng = random.Random(0)
    boots = sorted(statistics.median(rng.choices(rs, k=len(rs))) for _ in range(4000)) if rs else []
    return {"step": step, "ticks": ticks, "rows": rows, "median": statistics.median(rs) if rs else None,
            "ci": [boots[100], boots[3899]] if boots else None, "wins": sum(1 for x in rs if x > 1), "ties": sum(1 for x in rs if x == 1),
            "n": len(rs)}
