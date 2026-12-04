"""Candidate vs champion evaluation with a fixed decision rule (the Evaluator's tool).

    uv run python -m arena.evaluate --card C001 --server http://127.0.0.1:8081
    uv run python -m arena.evaluate --candidate 'py@origin/exp/C001:baseline:{"x":true}' \
        --champion py@main:baseline --label manual --server http://127.0.0.1:8081

With --card: candidate = `py@origin/<card.branch>:<champion strategy>:<champion params + card params>`,
champion = workflow/champion.json. Scenarios = workflow/scenarios.json (several hidden-setting
games, both auction strategies). Each game fills the 8 seeded seats with cand/champ alternating
(+ the champion's sparring zoo), seats rotated game to game. Bots are told nothing about settings.

Decision (constants below; change them only through a planner card):
  REJECT        candidate errors/tracebacks, more zero-store games than the champion, its worst
                score < (1 - MAX_WORST_DROP) x champion's worst, any scenario median ratio below
                1 - MAX_SCENARIO_REGRESSION, or mean median-ratio gain <= -MIN_GAIN
  ACCEPT        none of the above and mean median-ratio gain >= MIN_GAIN
  INCONCLUSIVE  otherwise (the planner decides: more games or close)
Writes workflow/reports/<label>-<ts>.md + .json; exit code 0 ACCEPT, 1 REJECT, 2 INCONCLUSIVE.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

from arena.board import find
from arena.match import REPO, resolve_ref, run_match
from spicebot.paths import longpath

MIN_GAIN = 0.02
MAX_SCENARIO_REGRESSION = 0.03
MAX_WORST_DROP = 0.10
WORKFLOW = REPO / "workflow"


def champion() -> dict:
    return json.loads((WORKFLOW / "champion.json").read_text(encoding="utf-8"))


def spec_of(ref: str, strategy: str, params: dict) -> str:
    return f"py@{ref}:{strategy}" + (f":{json.dumps(params, separators=(',', ':'))}" if params else "")


def count_errors(run_dir: str, teams: list[str]) -> int:
    n = 0
    for t in teams:
        p = longpath(Path(run_dir) / f"{t.replace(' ', '_')}.log")
        if p.exists():
            txt = p.read_text(encoding="utf-8", errors="replace")
            n += txt.count("Traceback") + txt.count(" ERROR ")
    return n


def evaluate(cand: str, champ: str, zoo: list[str], scenarios: list[dict], games: int,
             server: str, label: str) -> dict:
    per = {}  # scenario -> {"cand": [...], "champ": [...], ...}
    for sc in scenarios:
        rec = {"cand": [], "champ": [], "cand_zero": 0, "champ_zero": 0, "cand_err": 0, "champ_err": 0,
               "runs": []}
        # fill the 8 seeded seats: alternating cand/champ (crowded like the competition), then the zoo
        pairs = max(1, (8 - len(zoo)) // 2)
        base = [cand, champ] * pairs + list(zoo)
        for g in range(games):
            k = g % len(base)
            seats = base[k:] + base[:k]
            s = run_match(seats, server=server, ticks=sc["ticks"], tick_ms=sc.get("tick_ms", 500),
                          round_s=sc.get("round_s", 2), auction_strategy=sc.get("auction_strategy", "SEQUENTIAL"),
                          game_overrides=sc.get("game", {}), label=f"{label}-{sc['name']}-g{g}", quiet=True)
            rec["runs"].append(s["out"])
            for who, spec in (("cand", cand), ("champ", champ)):
                rows = [r for r in s["standings"] if r["bot"] == spec]
                rec[who] += [r["score"] for r in rows]
                rec[f"{who}_zero"] += sum(1 for r in rows if r["stores"] == 0)
                rec[f"{who}_err"] += count_errors(s["out"], [r["team"] for r in rows])
            print(f"  {sc['name']} g{g + 1}/{games}: cand={rec['cand'][-2:]} champ={rec['champ'][-2:]}", flush=True)
        rec["ratio"] = statistics.median(rec["cand"]) / max(1, statistics.median(rec["champ"]))
        per[sc["name"]] = rec
    cand_all = [x for r in per.values() for x in r["cand"]]
    champ_all = [x for r in per.values() for x in r["champ"]]
    gain = statistics.mean(r["ratio"] for r in per.values()) - 1
    reasons = []
    if sum(r["cand_err"] for r in per.values()):
        reasons.append("candidate logged errors/tracebacks")
    if sum(r["cand_zero"] for r in per.values()) > sum(r["champ_zero"] for r in per.values()):
        reasons.append("more zero-store (DNQ) games than the champion")
    if min(cand_all) < (1 - MAX_WORST_DROP) * min(champ_all):
        reasons.append(f"worst score {min(cand_all)} < {1 - MAX_WORST_DROP:.0%} of champion worst {min(champ_all)}")
    for name, r in per.items():
        if r["ratio"] < 1 - MAX_SCENARIO_REGRESSION:
            reasons.append(f"scenario {name}: median ratio {r['ratio']:.3f}")
    if gain <= -MIN_GAIN:
        reasons.append(f"mean median gain {gain:+.2%}")
    decision = "REJECT" if reasons else ("ACCEPT" if gain >= MIN_GAIN else "INCONCLUSIVE")
    return {"candidate": cand, "champion": champ, "zoo": zoo, "games_per_scenario": games,
            "gain": gain, "decision": decision, "reasons": reasons, "scenarios": per,
            "rule": {"MIN_GAIN": MIN_GAIN, "MAX_SCENARIO_REGRESSION": MAX_SCENARIO_REGRESSION,
                     "MAX_WORST_DROP": MAX_WORST_DROP}}


def report_md(res: dict, label: str) -> str:
    lines = [f"# Evaluation {label}", "", f"**Decision: {res['decision']}** — mean median gain {res['gain']:+.2%}", "",
             f"- candidate: `{res['candidate']}` ({res.get('candidate_sha', '?')[:12]})",
             f"- champion: `{res['champion']}` ({res.get('champion_sha', '?')[:12]})",
             f"- zoo: {res['zoo'] or '-'}; games per scenario: {res['games_per_scenario']}", ""]
    if res["reasons"]:
        lines += ["Reasons:"] + [f"- {r}" for r in res["reasons"]] + [""]
    lines += ["| scenario | cand median | champ median | ratio | cand min | champ min | zero-store c/h | errors c/h |",
              "|---|---|---|---|---|---|---|---|"]
    for name, r in res["scenarios"].items():
        lines.append(f"| {name} | {statistics.median(r['cand']):.0f} | {statistics.median(r['champ']):.0f} | "
                     f"{r['ratio']:.3f} | {min(r['cand'])} | {min(r['champ'])} | {r['cand_zero']}/{r['champ_zero']} | "
                     f"{r['cand_err']}/{r['champ_err']} |")
    def rel(d: str) -> str:  # machine-independent: relative to the repo root
        try:
            return Path(d).resolve().relative_to(REPO.resolve()).as_posix()
        except ValueError:
            return d
    lines += ["", "Run directories (on the evaluator's machine, git-ignored):"] + [
        f"- {rel(d)}" for r in res["scenarios"].values() for d in r["runs"]]
    return "\n".join(lines) + "\n"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="arena.evaluate")
    ap.add_argument("--card")
    ap.add_argument("--candidate")
    ap.add_argument("--champion")
    ap.add_argument("--ref", default=None, help="candidate git ref (default origin/<card branch>)")
    ap.add_argument("--games", type=int, default=4, help="games per scenario (seats rotate)")
    ap.add_argument("--scenarios", default=str(WORKFLOW / "scenarios.json"))
    ap.add_argument("--only", nargs="*", help="subset of scenario names")
    ap.add_argument("--server", default="http://127.0.0.1:8081")
    ap.add_argument("--label")
    a = ap.parse_args(argv)
    ch = champion()
    champ_spec = a.champion or spec_of(ch["ref"], ch["strategy"], ch["params"])
    if a.card:
        card = find(a.card)
        params = {**ch["params"], **card.params}
        cand_spec = a.candidate or spec_of(a.ref or f"origin/{card.meta['branch']}", ch["strategy"], params)
        label = a.label or card.id
    else:
        if not a.candidate:
            raise SystemExit("--card or --candidate is required")
        cand_spec, label = a.candidate, a.label or "manual"
    scenarios = json.loads(Path(a.scenarios).read_text(encoding="utf-8"))
    if a.only:
        scenarios = [s for s in scenarios if s["name"] in a.only]
    print(f"candidate {cand_spec}\nchampion  {champ_spec}\nscenarios {[s['name'] for s in scenarios]}", flush=True)
    res = evaluate(cand_spec, champ_spec, ch.get("zoo", []), scenarios, a.games, a.server, label)
    for k, spec in (("candidate_sha", cand_spec), ("champion_sha", champ_spec)):  # reproducibility
        head = spec.split(":", 1)[0]
        res[k] = resolve_ref(head[3:]) if head.startswith("py@") else "working-tree"

    ts = time.strftime("%Y%m%d-%H%M%S")
    out = WORKFLOW / "reports"
    out.mkdir(parents=True, exist_ok=True)
    md = out / f"{label}-{ts}.md"
    md.write_text(report_md(res, label), encoding="utf-8")
    (out / f"{label}-{ts}.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(report_md(res, label))
    print(f"report -> {md.relative_to(REPO).as_posix()}")
    raise SystemExit({"ACCEPT": 0, "REJECT": 1, "INCONCLUSIVE": 2}[res["decision"]])


if __name__ == "__main__":
    main()
