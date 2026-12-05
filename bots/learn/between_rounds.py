"""Between rounds on competition day: what did the last round look like, and should we change anything?

    cd bots
    uv run python -m learn.between_rounds ../runs/live/bot-*.jsonl --round 1   # summary + what-if (~2-4 min)
    uv run python -m learn.between_rounds ../runs/live/bot-*.jsonl --summary-only
    uv run python -m learn.between_rounds REC.jsonl --games 600 --round 2      # more games if the break allows

1. Reads the C++ bot's flight record(s) of the round (scripts/run-champion.sh -> runs/live/bot-*.jsonl; several
   files = restarts, merged by time) and prints what we observed: map size, teams, game length, what the bot
   learned (demand per customer, elasticity, cancel penalty), the auction, the final leaderboard and our rank.
2. Plays paired what-if games under *that round's conditions* (length, and demand/penalty when the bot was
   confident, fixed; the rest sampled; competition shape = 20 teams on 40-outpost maps; sniper and mixed auction
   regimes with the last-second jump emulated, as in learn.compare / docs/results/playing-research/lab.py; fresh
   seeds per round): the champion against small variations around it, mainly the carry-over of what it learned
   (play_dpc / play_k / play_penalty_pct), plus an A/A control (a 1-credit jump change) that measures the noise.
3. Judges each variant with the gate's rules (median gain >= 1.5 %, 95 % CI above 1, no extra zero-store games),
   and recommends a switch only if it also clears the A/A noise floor. It never switches anything by itself:
   it writes runs/between/<run>/champion_candidate.json and prints the CHAMPION_FILE=... relaunch (humans decide).

Several variants are tested at once, so a single "accept" is a little optimistic (multiple comparisons); the
A/A control and the 1.5 % minimum keep that small, and the output says how many were tried.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from learn.gates import bootstrap_median_ci

REPO = Path(__file__).resolve().parents[2]
MAX_CONTRACT_FRACTION = 0.1  # server: duration cap = max(1, floor(T * 0.1)) (docs/GAME_MANUAL.md)


# ------------------------------------------------------------------ 1. read the round
@dataclass
class Round:
    team: str | None = None
    strategy: str | None = None
    params: dict = field(default_factory=dict)
    zones: list[dict] = field(default_factory=list)       # name, population, stores
    suppliers: list[dict] = field(default_factory=list)   # id, price, capacity
    n_stores: int | None = None
    n_teams: int | None = None
    cap: int | None = None                                # contract duration cap from the probe
    last_tick: int = 0                                    # last PLAYING tick seen
    learned: dict = field(default_factory=dict)           # last 'explain' note (dpc, k, penalty_pct, ...)
    auctions: list[dict] = field(default_factory=list)    # closed rounds: store, price, winner, ours
    leaderboard: list[dict] = field(default_factory=list)
    rank: int | None = None
    score: int | None = None
    files: int = 0
    restarts: int = 0

    def length_bounds(self) -> tuple[int, int] | None:
        """playing_ticks range implied by the cap probe (cap = max(1, floor(0.1 T)))."""
        if not self.cap:
            return None
        if self.cap <= 1:
            return 1, max(1, math.ceil(2 / MAX_CONTRACT_FRACTION) - 1)
        return math.ceil(self.cap / MAX_CONTRACT_FRACTION), math.ceil((self.cap + 1) / MAX_CONTRACT_FRACTION) - 1

    def playing_ticks(self) -> int | None:
        """Best estimate of the round's length: the last tick we saw if the game finished, inside the probe range."""
        if self.leaderboard and self.last_tick:  # the round finished: we saw its whole length
            return self.last_tick
        b = self.length_bounds()
        return max(b[0], self.last_tick) if b else (self.last_tick or None)


def read_records(paths: list[str | Path]) -> list[dict]:
    recs: list[dict] = []
    for p in paths:
        with open(p, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        recs.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue  # a half-written last line after a crash
    recs.sort(key=lambda r: r.get("t", 0))
    return recs


def parse_round(paths: list[str | Path]) -> Round:
    rd = Round(files=len(paths))
    recs = read_records(paths)
    zone_stats: dict[str, dict] = {}
    for r in recs:
        k, what = r.get("k"), r.get("what")
        if k == "note":
            if what == "start":
                rd.strategy, rd.params = r.get("strategy"), r.get("params") or {}
                rd.restarts += 1
            elif what == "world":
                rd.zones, rd.suppliers = r.get("zones") or [], r.get("suppliers") or []
                rd.n_stores = len(r.get("stores") or []) or rd.n_stores
                rd.n_teams = r.get("n_teams") or rd.n_teams
                rd.team = r.get("team") or rd.team
            elif what == "sync" and r.get("stores"):
                rd.n_stores = rd.n_stores or int(r["stores"])
            elif what == "cap_probe" and r.get("cap"):
                rd.cap = int(r["cap"])
            elif what == "playing_start":
                c = (r.get("settings") or {}).get("max_contract_duration")
                rd.cap = rd.cap or (int(c) if c else None)
            elif what == "explain":
                rd.learned = dict(r.get("values") or {})
            elif what == "finished":
                rd.leaderboard = r.get("leaderboard") or []
                rd.rank = r.get("rank")
                me = r.get("me") or {}
                rd.score = me.get("score")
                rd.team = me.get("teamName") or rd.team
        elif k == "event":
            d = r.get("data") or {}
            ev = r.get("event")
            if ev == "tick":
                if d.get("phase") in ("PLAYING", "FINISHED"):  # the last tick arrives with FINISHED
                    rd.last_tick = max(rd.last_tick, int(d.get("tick") or 0))
                if d.get("leaderboard"):
                    rd.n_teams = len(d["leaderboard"])
            elif ev == "auction" and d.get("status") == "CLOSED":
                rd.auctions.append({"store": d.get("storeName"), "price": d.get("currentHighBid"),
                                    "winner": d.get("currentLeader"), "zones": d.get("zoneNames") or []})
            elif ev == "zone-stats":  # fallback for records without the 'world' note
                for z in d.get("zones") or []:
                    zone_stats[z.get("zoneName")] = {"name": z.get("zoneName"), "population": z.get("population"),
                                                     "stores": sum(1 for s in z.get("stores") or [] if s.get("storeId"))}
    if not rd.zones and zone_stats:
        rd.zones = list(zone_stats.values())
    rd.restarts = max(0, rd.restarts - 1)
    for a in rd.auctions:
        a["ours"] = bool(rd.team) and a["winner"] == rd.team
    return rd


def summary(rd: Round) -> str:
    L = []
    pop = sum(int(z.get("population") or 0) for z in rd.zones)
    L.append(f"Round seen from {rd.files} flight record(s){f' ({rd.restarts} restart(s))' if rd.restarts else ''}"
             f"{f', team {rd.team}' if rd.team else ''}, bot {rd.strategy or '?'}.")
    L.append(f"Map: {rd.n_stores or '?'} outposts, {len(rd.zones) or '?'} zones, {pop or '?'} people"
             f"{f', {len(rd.suppliers)} suppliers' if rd.suppliers else ''}; {rd.n_teams or '?'} teams.")
    if rd.suppliers:
        ps = sorted(int(s.get("price") or 0) for s in rd.suppliers)
        L.append(f"Suppliers: list prices {ps[0]}-{ps[-1]}, capacity {sum(int(s.get('capacity') or 0) for s in rd.suppliers)} units/tick in total.")
    b = rd.length_bounds()
    L.append(f"Game length: played {rd.last_tick} ticks" + (f" (contract cap {rd.cap} -> length {b[0]}-{b[1]})" if b else "") + ".")
    if rd.learned:
        g = rd.learned
        conf = "confident" if g.get("demand_confident") else "not yet confident"
        pen = f"{int(g['penalty_pct'])}%" if g.get("penalty_known") else "not inferred"
        L.append(f"Learned: demand per customer {g.get('dpc', float('nan')):.2f}, elasticity {g.get('k', float('nan')):.2f} "
                 f"({conf}, {int(g.get('demand_obs', 0))} observations), cancel penalty {pen}.")
    else:
        L.append("Learned: no 'explain' notes in this record (older bot build) -> demand settings are sampled.")
    if rd.auctions:
        ours = [a for a in rd.auctions if a["ours"]]
        prices = sorted(int(a["price"] or 0) for a in rd.auctions if a["winner"])
        unsold = sum(1 for a in rd.auctions if not a["winner"])
        med = prices[len(prices) // 2] if prices else 0
        L.append(f"Auction: {len(rd.auctions)} outposts, {len(prices)} sold (median price {med}), {unsold} unsold; "
                 f"we won {len(ours)}" + (": " + ", ".join(f"{a['store']} for {a['price']}" for a in ours) if ours else "") + ".")
    if rd.leaderboard:
        top = rd.leaderboard[0]
        L.append(f"Result: rank {rd.rank} of {len(rd.leaderboard)}, score {rd.score:,}"
                 f" (winner {top.get('teamName')} {int(top.get('score') or 0):,}).")
    else:
        L.append("Result: no FINISHED note (round still running, or the record ends early).")
    return "\n".join(L)


# ------------------------------------------------------------------ 2. what-if games for this round
JUMP_MIN, JUMP_MAX = 1500, 3000  # live runtime defaults when the champion has no snipe_jump_* params


def variants(champion: dict, rd: Round | None = None) -> dict[str, dict]:
    """label -> live params: the champion, an A/A control, and small steps around the champion.

    The main lever is the carry-over (Ioan, docs/results/playing-research/README.md section 2): start the next
    round already knowing what this round taught us (play_dpc / play_k / play_penalty_pct), in case the
    organizers keep the hidden settings between rounds."""
    p = dict(champion["params"])
    jmin, jmax = int(p.get("snipe_jump_min", JUMP_MIN)), int(p.get("snipe_jump_max", JUMP_MAX))
    out = {"A": p,
           # A/A control: a change too small to matter (jump +1 credit) -> its spread = this run's noise floor
           "A_again": {**p, "snipe_jump_min": jmin + 1, "snipe_jump_max": jmax + 1}}
    g = (rd.learned if rd else {}) or {}
    carry = {}
    if g.get("demand_confident") and g.get("dpc") and g.get("k"):
        carry |= {"play_dpc": round(float(g["dpc"]), 4), "play_k": round(float(g["k"]), 4)}
    if g.get("penalty_known"):
        carry["play_penalty_pct"] = int(g["penalty_pct"])
    if carry:
        out["carry-over"] = {**p, **carry}
    if "select_top_mult" in p:
        out["select 1.0"] = {**p, "select_top_mult": 1.0}
        out["select 2.0"] = {**p, "select_top_mult": 2.0}
    if "select_min_owned" in p:
        out["min owned 2"] = {**p, "select_min_owned": 2}
    out["jump low"] = {**p, "snipe_jump_min": jmin // 2, "snipe_jump_max": jmax // 2}
    out["jump high"] = {**p, "snipe_jump_min": jmin * 2, "snipe_jump_max": jmax * 2}
    if p.get("price_discount_long"):
        out["discount off"] = {**p, "price_discount_long": 0}
    return out


def observed_settings(rd: Round) -> dict:
    """Hidden settings fixed to what the round showed (the rest stays sampled from the priors, per game)."""
    st: dict = {}
    T = rd.playing_ticks()
    if T:
        st["playing_ticks"] = int(T)
    g = rd.learned
    if g.get("demand_confident") and g.get("dpc") and g.get("k"):
        st["demand_per_customer"] = round(float(g["dpc"]), 4)
        st["elasticity_k"] = round(float(g["k"]), 4)
    if g.get("penalty_known"):
        st["cancel_penalty_pct"] = int(g["penalty_pct"])
    return st


def sim_spec(strategy: str, params: dict, playing_ticks: int | None) -> dict:
    """Live params -> sim policy. The live runtime does the last-second jump bid (snipe_jump_min/max);
    the sim emulates it with the sniper wrapper (jump/jump_max), as learn.compare / playing-research/lab.py do.
    playing_ticks: announced on competition day (--playing-ticks), so every variant knows it."""
    inner = {k: v for k, v in params.items() if not k.startswith("snipe_jump_")}
    if playing_ticks:
        inner["playing_ticks"] = int(playing_ticks)
    jmin, jmax = int(params.get("snipe_jump_min", JUMP_MIN)), int(params.get("snipe_jump_max", JUMP_MAX))
    return {"name": "sniper", "params": {"inner": strategy, "inner_params": inner, "jump": jmin, "jump_max": jmax}}


@dataclass
class Verdict:
    label: str
    games: int
    median: float
    ci_low: float
    ci_high: float
    better: float
    p10: float
    extra_zero: int
    accept: bool
    reasons: list[str]


def judge(label: str, rows: list[dict], min_gain: float = 0.015) -> Verdict:
    """The gate's rules (learn.gates) on compare's paired rows (cand / base = candidate / champion, same game)."""
    r = sorted(x["cand"] / x["base"] for x in rows if x["base"] > 0)
    med = statistics.median(r)
    lo, hi = bootstrap_median_ci(r)
    ties = sum(1 for x in r if x == 1.0)
    better = sum(1 for x in r if x > 1.0) / max(1, len(r) - ties)
    zero = sum(x["cand_zero"] for x in rows) - sum(x["base_zero"] for x in rows)
    reasons = []
    if lo <= 1.0:
        reasons.append("worse" if hi < 1.0 and med < 1 - min_gain else "CI not above 1.0")
    if med < 1 + min_gain:
        reasons.append(f"gain {med - 1:+.1%} < {min_gain:.1%}")
    if zero > 0:
        reasons.append(f"{zero} more zero-store games")
    return Verdict(label, len(r), med, lo, hi, better, r[len(r) // 10], zero, not reasons, reasons)


def recommend(verdicts: list[Verdict]) -> str | None:
    """Best accepted variant whose whole CI clears the A/A control's noise and whose worst decile is no worse
    than the control's (minus 0.02). None if the control itself 'passes' (too noisy to act on)."""
    ctl = next((v for v in verdicts if v.label == "A_again"), None)
    if ctl is not None and ctl.accept:
        return None
    noise = max(abs(ctl.ci_low - 1), abs(ctl.ci_high - 1)) if ctl else 0.0
    p10_floor = (ctl.p10 - 0.02) if ctl else 0.0
    ok = [v for v in verdicts if v.label != "A_again" and v.accept and v.ci_low > 1 + noise and v.p10 >= p10_floor]
    return max(ok, key=lambda v: v.median).label if ok else None


def run_whatif(rd: Round, champion: dict, games: int, start: int, workers: int,
               regimes=("sniper", "mixed"), fields=("mix",), progress=print,
               next_ticks: int | None = None) -> tuple[list[Verdict], dict]:
    from learn import compare  # loads the engine DLL; kept out of the summary/tests import path

    override = observed_settings(rd)
    if next_ticks:  # the next round's announced length (each round announces its own)
        override["playing_ticks"] = int(next_ticks)
    T = override.get("playing_ticks")
    vs = variants(champion, rd)
    base = sim_spec(champion["strategy"], vs["A"], T)
    per = max(1, games // len(regimes))
    verdicts, raw = [], {}
    for lab, prm in vs.items():
        if lab == "A":
            continue
        cand = sim_spec(champion["strategy"], prm, T)
        rows = []
        for i, reg in enumerate(regimes):
            rows += compare.run(cand, base, per, list(fields), workers, start=start + i * 100_000,
                                override=override, regime=reg)
        v = judge(lab, rows)
        verdicts.append(v)
        raw[lab] = rows
        progress(f"  {lab:<13} {v.median:>7.3f}  [{v.ci_low:.3f}, {v.ci_high:.3f}]  {v.better:>5.0%}  "
                 f"{v.p10:>5.2f}  {'ACCEPT' if v.accept else 'no: ' + '; '.join(v.reasons)}")
    return verdicts, raw


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("records", nargs="+", help="flight record(s) of the round: runs/live/bot-*.jsonl")
    ap.add_argument("--games", type=int, default=300, help="paired games per variant, split over the regimes")
    ap.add_argument("--round", type=int, default=1, help="which round just ended (selects a fresh seed block)")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 4) - 2))
    ap.add_argument("--champion", default=str(REPO / "workflow" / "champion.json"))
    ap.add_argument("--fields", default="mix", help="learn.compare rival fields (mix, zoo, self, smart9, smart18)")
    ap.add_argument("--out", default=None, help="output folder (default runs/between/<time>-r<round>)")
    ap.add_argument("--next-ticks", type=int, default=None,
                    help="the next round's announced playingTicks (default: this round's length)")
    ap.add_argument("--summary-only", action="store_true")
    a = ap.parse_args()

    rd = parse_round(a.records)
    print(summary(rd))
    if a.summary_only:
        return
    champion = json.loads(Path(a.champion).read_text(encoding="utf-8"))
    vs = variants(champion, rd)
    fixed_st = observed_settings(rd) | ({"playing_ticks": a.next_ticks} if a.next_ticks else {})
    fixed = ", ".join(f"{k}={v}" for k, v in fixed_st.items()) or "nothing (all sampled)"
    n_var = len(vs) - 1
    print(f"\nWhat-if: {n_var} variants x {a.games} paired games vs the champion (half sniper, half mixed auctions; "
          f"20 teams on 40-outpost maps, field {a.fields}; fixed from this round: {fixed}; every variant knows the length).")
    print(f"  {'variant':<13} {'median':>7}  {'95% CI':<16} {'better':>6} {'p10':>5}  verdict", flush=True)
    t0 = time.time()
    verdicts, raw = run_whatif(rd, champion, a.games, start=1_000_000 * (a.round + 1), workers=a.workers,
                               fields=tuple(a.fields.split(",")), progress=lambda s: print(s, flush=True),
                               next_ticks=a.next_ticks)
    secs = time.time() - t0
    best = recommend(verdicts)
    ctl = next((v for v in verdicts if v.label == "A_again"), None)
    out = Path(a.out) if a.out else REPO / "runs" / "between" / f"{time.strftime('%Y%m%d-%H%M%S')}-r{a.round}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(
        {"round": a.round, "observed": rd.__dict__ | {"length_bounds": rd.length_bounds()},
         "fixed_settings": fixed_st, "variants": vs, "seconds": secs,
         "verdicts": [v.__dict__ for v in verdicts], "recommendation": best}, indent=1, default=str), encoding="utf-8")
    (out / "games.json").write_text(json.dumps(raw), encoding="utf-8")
    print(f"done in {secs:.0f} s.")
    if ctl:
        print(f"Noise floor (A_again = the champion with a 1-credit-higher jump): {ctl.median:.3f} "
              f"[{ctl.ci_low:.3f}, {ctl.ci_high:.3f}], p10 {ctl.p10:.2f} -> a switch must clear that.")
    print(f"{n_var - (ctl is not None)} variants tested at once: a lone ACCEPT is slightly optimistic. Files: {out}")
    if best:
        cand = {**champion, "params": dict(vs[best]), "between_rounds": {"variant": best, "from": str(out)}}
        cf = out / "champion_candidate.json"
        cf.write_text(json.dumps(cand, indent=1), encoding="utf-8")
        print(f"RECOMMENDATION: switch to '{best}' for the next round (humans decide). Relaunch with:\n"
              f"  CHAMPION_FILE={cf.as_posix()} bash scripts/run-champion.sh --server <URL> --api-key \"$SPICE_API_KEY\""
              f" --playing-ticks <T>")
    else:
        print("RECOMMENDATION: keep the champion. Relaunch as before:\n"
              "  bash scripts/run-champion.sh --server <URL> --api-key \"$SPICE_API_KEY\" --playing-ticks <T>")


if __name__ == "__main__":
    sys.exit(main())
