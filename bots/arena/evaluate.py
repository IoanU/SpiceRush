"""Candidate vs champion evaluation with a fixed decision rule (the Evaluator's tool).

    uv run python -m arena.evaluate --card C001 --server http://127.0.0.1:8081
    uv run python -m arena.evaluate --candidate 'py@origin/exp/C001:baseline:{"x":true}' \
        --champion py@main:baseline --label manual --server http://127.0.0.1:8081

With --card: candidate = `py@origin/<card.branch>:<champion strategy>:<champion params + card params>`,
champion = workflow/champion.json. Scenarios = workflow/scenarios.json (hidden-setting games, SEQUENTIAL
auction, 20 teams on the 40-store maps in workflow/maps; docs/RULES_UPDATE.md). Each game seats candidate and
champion 2 + 2 next to the opponent field (C++ zoo, defending elite, rotating research profiles); seats shift
game to game. Bots are told nothing about settings.

Decision (constants below; change them only through a planner card). Two rules, `--rule`:
  "median" (default until the humans approve "paired"; unpaired medians over all seats of a scenario):
  REJECT        candidate errors/tracebacks, more zero-store games than the champion, its worst
                score < (1 - MAX_WORST_DROP) x champion's worst, any scenario median ratio below
                1 - MAX_SCENARIO_REGRESSION, or mean median-ratio gain <= -MIN_GAIN
  ACCEPT        none of the above and mean median-ratio gain >= MIN_GAIN
  INCONCLUSIVE  otherwise (the planner decides: more games or close)
  "paired" (MATEI 2026-12-05): per game g, r_g = median(candidate seats) / median(champion seats) of the SAME
  game (same map, rivals, settings -> the game-to-game noise cancels). Scenario ratio = median of r_g,
  95% CI by bootstrapping games (not seats). Same errors / zero-store / worst-score vetoes; a scenario vetoes
  only if its CI upper bound < 1 - MAX_SCENARIO_REGRESSION (a clear regression, not noise); gain = mean
  of the scenario ratios - 1; REJECT if gain <= -MIN_GAIN; ACCEPT needs gain >= MIN_GAIN AND the pooled 95% CI
  of that gain (bootstrap: games resampled within each scenario) above 0 - otherwise INCONCLUSIVE (more
  games). Both rules are always computed and reported; `rule` picks the one that decides.
Writes workflow/reports/<label>-<ts>.md + .json; exit code 0 ACCEPT, 1 REJECT, 2 INCONCLUSIVE.
"""

from __future__ import annotations

import argparse
import json
import statistics
import uuid
import time
from pathlib import Path

from arena import opponents
from arena.admin import LOCAL_TEAM_NAMES
from arena.maps import map_path
from arena.board import find
from arena.match import REPO, resolve_ref, run_match
import random

from learn.gates import _quantile, bootstrap_median_ci
from spicebot.paths import longpath

MIN_GAIN = 0.02
MAX_SCENARIO_REGRESSION = 0.03
MAX_WORST_DROP = 0.10
RULES = ("median", "paired")
DEFAULT_RULE = "median"  # switch to "paired" only after the humans approve (ADR-level change)
WORKFLOW = REPO / "workflow"


def champion() -> dict:
    return json.loads((WORKFLOW / "champion.json").read_text(encoding="utf-8"))


def spec_of(ref: str, strategy: str, params: dict, runtime: str = "py") -> str:
    """Bot spec for arena.match; runtime "py" (spicebot) or "cpp" (spicebot_cpp + engine policy)."""
    return f"{runtime}@{ref}:{strategy}" + (f":{json.dumps(params, separators=(',', ':'))}" if params else "")


def count_errors(run_dir: str, teams: list[str], require_finish: bool = False) -> int:
    n = 0
    for t in teams:
        p = longpath(Path(run_dir) / f"{t.replace(' ', '_')}.log")
        if p.exists():
            txt = p.read_text(encoding="utf-8", errors="replace")
            n += txt.count("Traceback") + txt.count(" ERROR ") + txt.count("fatal:")
            if require_finish and "FINISHED" not in txt:
                n += 1
        elif require_finish:
            n += 1
    return n


def evaluate(cand: str, champ: str, zoo: list[str], scenarios: list[dict], games: int,
             server: str, label: str, *, research=None, elite=None, live_zoo=(), zoo_copies=1,
             rule: str = DEFAULT_RULE) -> dict:
    per = {}  # scenario -> {"cand": [...], "champ": [...], ...}
    for sc in scenarios:
        rec = {"cand": [], "champ": [], "cand_zero": 0, "champ_zero": 0, "cand_err": 0, "champ_err": 0,
               "runs": [], "games": []}
        rec["panel_stats"] = {}
        rec["starting_balance"] = int(sc.get("game", {}).get("startingBalance", START_BALANCE))
        for g in range(games):
            n_seats = int(sc.get("teams", 8))  # competition day: 20 teams on a 40-store map
            maps = sc.get("maps") or []
            map_zip = map_path(maps[g % len(maps)]) if maps else None
            panel = (opponents.field(research, elite, zoo, g, live_zoo, seats=n_seats, copies=zoo_copies) if research
                     else list(zoo))
            # Track roles through rotation: the same spec can legitimately occupy
            # champion, candidate and historical seats in the same game.
            pairs = max(1, (n_seats - len(panel)) // 2)
            slots = [("cand", cand), ("champ", champ)] * pairs
            slots.extend((f"opponent:{spec}", spec) for spec in panel)
            while len(slots) < n_seats and panel:
                spec = panel[(g + len(slots)) % len(panel)]
                slots.append((f"opponent:{spec}", spec))
            # 8 seats: in four games both candidate seats together visit all eight teams.
            k = (0, 1, 4, 5, 2, 3, 6, 7)[g % 8] if n_seats == 8 else (g * 2 * pairs) % n_seats
            slots = slots[k:] + slots[:k]
            teams = dict(zip(LOCAL_TEAM_NAMES, slots))
            s = run_match([spec for _, spec in slots], server=server, ticks=sc["ticks"],
                          tick_ms=sc.get("tick_ms", 500), round_s=sc.get("round_s", 2),
                          auction_strategy=sc.get("auction_strategy", "SEQUENTIAL"),
                          game_overrides=sc.get("game", {}), label=f"{label}-{sc['name']}-g{g}", quiet=True,
                          map_zip=map_zip)
            if s["status"] != "FINISHED" or sorted(r["team"] for r in s["standings"]) != sorted(teams):
                raise RuntimeError(f"Incomplete standings: {s['out']}")
            rec["runs"].append(s["out"])
            game = {"cand": [], "champ": []}
            rec["games"].append(game)
            for row in s["standings"]:
                role, spec = teams[row["team"]]
                if row["bot"] != spec:
                    raise RuntimeError(f"Unexpected seat assignment: {s['out']}")
                stats = rec["panel_stats"].setdefault(role, {"scores": [], "zero": 0, "errors": 0})
                runtime = spec.partition(":")[0].partition("@")[0]
                errors = count_errors(s["out"], [row["team"]], runtime in ("py", "cpp"))
                stats["scores"].append(row["score"])
                stats["zero"] += row["stores"] == 0
                stats["errors"] += errors
                if role in ("cand", "champ"):
                    rec[role].append(row["score"])
                    game[role].append(row["score"])
                    rec[role + "_zero"] += row["stores"] == 0
                    rec[role + "_err"] += errors
            print(f"  {sc['name']} g{g + 1}/{games}: cand={rec['cand'][-2:]} champ={rec['champ'][-2:]}", flush=True)
        per[sc["name"]] = rec
    res = decide(per, rule)
    res.update({"candidate": cand, "champion": champ, "zoo": zoo, "games_per_scenario": games})
    return res


def game_ratios(rec: dict) -> list[float]:
    """Per-game paired ratios median(cand seats) / median(champ seats). Old reports without "games": the
    flat score lists are split into equal consecutive chunks (one chunk per game, run order)."""
    games = rec.get("games")
    if not games:
        n = len(rec.get("runs", [])) or 1
        kc, kh = len(rec["cand"]) // n, len(rec["champ"]) // n
        games = [{"cand": rec["cand"][i * kc:(i + 1) * kc], "champ": rec["champ"][i * kh:(i + 1) * kh]}
                 for i in range(n)]
    return [statistics.median(g["cand"]) / max(1, statistics.median(g["champ"]))
            for g in games if g["cand"] and g["champ"]]


def pooled_ci(per: dict, n_boot: int = 2000, alpha: float = 0.05, seed: int = 12345) -> tuple[float, float]:
    """CI of mean-over-scenarios(median paired ratio) - 1, resampling games within each scenario."""
    rng = random.Random(seed)
    rs = [r["game_ratios"] for r in per.values()]
    vals = sorted(statistics.mean(statistics.median(rng.choices(x, k=len(x))) for x in rs) - 1
                  for _ in range(n_boot))
    return _quantile(vals, alpha / 2), _quantile(vals, 1 - alpha / 2)


def decide(per: dict, rule: str = DEFAULT_RULE) -> dict:
    """Both rules on the per-scenario records; `rule` decides. Adds ratio/paired fields to each record."""
    if rule not in RULES:
        raise ValueError(f"rule must be one of {RULES}")
    for r in per.values():
        r["ratio"] = statistics.median(r["cand"]) / max(1, statistics.median(r["champ"]))
        rs = game_ratios(r)
        r["game_ratios"] = rs
        r["paired_ratio"] = statistics.median(rs)
        r["paired_ci"] = list(bootstrap_median_ci(rs)) if len(rs) > 1 else [rs[0], rs[0]]
    cand_all = [x for r in per.values() for x in r["cand"]]
    champ_all = [x for r in per.values() for x in r["champ"]]
    common = []
    if sum(r["cand_err"] for r in per.values()):
        common.append("candidate logged errors/tracebacks")
    if sum(r["cand_zero"] for r in per.values()) > sum(r["champ_zero"] for r in per.values()):
        common.append("more zero-store (DNQ) games than the champion")
    if min(cand_all) < (1 - MAX_WORST_DROP) * min(champ_all):
        common.append(f"worst score {min(cand_all)} < {1 - MAX_WORST_DROP:.0%} of champion worst {min(champ_all)}")
    out = {}
    for name in RULES:
        if name == "median":
            gain = statistics.mean(r["ratio"] for r in per.values()) - 1
            reasons = list(common) + [f"scenario {s}: median ratio {r['ratio']:.3f}" for s, r in per.items()
                                      if r["ratio"] < 1 - MAX_SCENARIO_REGRESSION]
            if gain <= -MIN_GAIN:
                reasons.append(f"mean median gain {gain:+.2%}")
        else:
            gain = statistics.mean(r["paired_ratio"] for r in per.values()) - 1
            reasons = list(common) + [
                f"scenario {s}: paired ratio {r['paired_ratio']:.3f}, 95% CI upper {r['paired_ci'][1]:.3f} "
                f"< {1 - MAX_SCENARIO_REGRESSION:.2f}" for s, r in per.items()
                if r["paired_ci"][1] < 1 - MAX_SCENARIO_REGRESSION]
            if gain <= -MIN_GAIN:
                reasons.append(f"mean paired gain {gain:+.2%}")
        ok = gain >= MIN_GAIN
        out[name] = {"gain": gain, "reasons": reasons}
        if name == "paired":
            out[name]["gain_ci"] = list(pooled_ci(per))
            ok = ok and out[name]["gain_ci"][0] > 0
        out[name]["decision"] = "REJECT" if reasons else ("ACCEPT" if ok else "INCONCLUSIVE")
    return {"gain": out[rule]["gain"], "decision": out[rule]["decision"], "reasons": out[rule]["reasons"],
            "rule_used": rule, "by_rule": out, "scenarios": per,
            "rule": {"MIN_GAIN": MIN_GAIN, "MAX_SCENARIO_REGRESSION": MAX_SCENARIO_REGRESSION,
                     "MAX_WORST_DROP": MAX_WORST_DROP}}


START_BALANCE = 100_000  # every team starts the auction with this cash unless a scenario overrides it


def _start(rec: dict) -> int:
    return int(rec.get("starting_balance", START_BALANCE))


def _short(spec: str) -> str:
    """Human name for a bot spec: research opponents by their opponents.json name."""
    try:
        cfg = json.loads((WORKFLOW / "opponents.json").read_text(encoding="utf-8"))
        _, _, rest = spec.partition(":")
        _, _, params = rest.partition(":")
        p = json.loads(params or "{}")
        for bot in cfg.get("research", []):
            if p == bot["params"]:
                return bot["name"]
    except (OSError, ValueError, KeyError):
        pass
    kind, _, rest = spec.partition(":")
    policy, _, params = rest.partition(":")
    runtime = kind.split("@")[0]
    return f"{runtime}:{policy}" + (f" {params}" if params and len(params) < 60 else (" (params)" if params else ""))


def _stats(scores: list, start: int) -> dict:
    return {"n": len(scores), "median": statistics.median(scores), "mean": statistics.mean(scores),
            "min": min(scores), "max": max(scores), "profit_median": statistics.median(scores) - start,
            "profit_mean": statistics.mean(scores) - start}


def money_tables(res: dict) -> list[str]:
    """How much each bot actually makes: final net worth and profit over the starting cash."""
    pooled: dict[str, list] = {}
    start = START_BALANCE
    for rec in res["scenarios"].values():
        start = _start(rec)
        pooled.setdefault("candidate", []).extend(rec["cand"])
        pooled.setdefault("champion", []).extend(rec["champ"])
        for role, st in (rec.get("panel_stats") or {}).items():
            if role.startswith("opponent:"):
                pooled.setdefault(_short(role.partition(":")[2]), []).extend(st["scores"])
    lines = [f"## How much each bot makes (final net worth; every bot starts with {start:,} cash)", "",
             "| bot | games | median score | mean score | worst | best | profit (median) | profit (mean) |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    order = ["candidate", "champion"] + sorted(k for k in pooled if k not in ("candidate", "champion"))
    for name in order:
        if pooled.get(name):
            m = _stats(pooled[name], start)
            lines.append(f"| **{name}** | {m['n']} | {m['median']:,.0f} | {m['mean']:,.0f} | {m['min']:,} | "
                         f"{m['max']:,} | {m['profit_median']:+,.0f} | {m['profit_mean']:+,.0f} |")
    lines += ["", "Per scenario (candidate vs champion):", "",
              "| scenario | candidate median | candidate mean | candidate profit (median) | champion median | "
              "champion mean | champion profit (median) | difference (median) |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for name, rec in res["scenarios"].items():
        c, h = _stats(rec["cand"], _start(rec)), _stats(rec["champ"], _start(rec))
        lines.append(f"| {name} | {c['median']:,.0f} | {c['mean']:,.0f} | {c['profit_median']:+,.0f} | "
                     f"{h['median']:,.0f} | {h['mean']:,.0f} | {h['profit_median']:+,.0f} | "
                     f"{c['median'] - h['median']:+,.0f} |")
    return lines + [""]


def report_md(res: dict, label: str) -> str:
    rule = res.get("rule_used", "median")
    lines = [f"# Evaluation {label}", "", f"**Decision: {res['decision']}** — rule `{rule}`, mean "
             f"{'paired' if rule == 'paired' else 'median'} gain {res['gain']:+.2%}", ""]
    if by := res.get("by_rule"):
        lines += [f"- rule `{k}`: {v['decision']}, gain {v['gain']:+.2%}"
                  + (f" [95% CI {v['gain_ci'][0]:+.2%}, {v['gain_ci'][1]:+.2%}]" if "gain_ci" in v else "")
                  + (f" ({'; '.join(v['reasons'])})"
                  if v["reasons"] else "") for k, v in by.items()] + [""]
    lines += [
             f"- candidate: `{res['candidate']}` ({res.get('candidate_sha', '?')[:12]})",
             f"- champion: `{res['champion']}` ({res.get('champion_sha', '?')[:12]})",
             f"- zoo: {res['zoo'] or '-'}; games per scenario: {res['games_per_scenario']}", ""]
    lines += money_tables(res)
    if panel := res.get("opponent_pool"):
        lines += ["Research rotation: " + ", ".join(f"`{bot}`" for bot in panel["research"]),
                  "", "Defending elite: " + ", ".join(f"`{bot}`" for bot in panel["elite"]), ""]
        if panel.get("zoo"):
            lines += ["C++ zoo bots (20 seats: zoo_copies seats each, every game; 8 seats: one rotating seat): " + ", ".join(f"`{bot}`" for bot in panel["zoo"]), ""]
    if update := res.get("opponent_update"):
        lines += ["| Eligible opponent | Mean scenario score ratio |", "|---|---:|"]
        for spec, score in sorted(update["scores"].items(), key=lambda item: -item[1]):
            lines.append(f"| `{spec}` | {score:.3f} |")
        lines += ["", "Next elite: " + ", ".join(f"`{bot}`" for bot in update["after"]), ""]
    if res["reasons"]:
        lines += ["Reasons:"] + [f"- {r}" for r in res["reasons"]] + [""]
    lines += ["| scenario | cand median | champ median | ratio (unpaired) | paired ratio [95% CI over games] | "
              "cand min | champ min | zero-store c/h | errors c/h |",
              "|---|---|---|---|---|---|---|---|---|"]
    for name, r in res["scenarios"].items():
        pr = (f"{r['paired_ratio']:.3f} [{r['paired_ci'][0]:.3f}, {r['paired_ci'][1]:.3f}]"
              if "paired_ratio" in r else "-")
        lines.append(f"| {name} | {statistics.median(r['cand']):.0f} | {statistics.median(r['champ']):.0f} | "
                     f"{r['ratio']:.3f} | {pr} | {min(r['cand'])} | {min(r['champ'])} | {r['cand_zero']}/{r['champ_zero']} | "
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
    ap.add_argument("--rule", choices=RULES, default=DEFAULT_RULE,
                    help="decision rule (paired = per-game paired ratios + bootstrap CI over games)")
    ap.add_argument("--rescore", nargs="+", metavar="REPORT.json",
                    help="re-decide existing JSON reports with both rules (no games) and print the verdicts")
    ap.add_argument("--render", nargs="+", metavar="REPORT.json",
                    help="only rebuild the .md of existing JSON reports (no games)")
    a = ap.parse_args(argv)
    if a.rescore:
        for f in a.rescore:
            old = json.loads(Path(f).read_text(encoding="utf-8"))
            new = decide(old["scenarios"], a.rule)
            print(f"{Path(f).name}: stored {old['decision']} ({old['gain']:+.2%}) | " + " | ".join(
                f"{k}: {v['decision']} ({v['gain']:+.2%}"
                + (f" CI [{v['gain_ci'][0]:+.2%}, {v['gain_ci'][1]:+.2%}]" if "gain_ci" in v else "") + ")"
                for k, v in new["by_rule"].items()))
            for name, r in new["scenarios"].items():
                print(f"   {name}: unpaired {r['ratio']:.3f}  paired {r['paired_ratio']:.3f} "
                      f"[{r['paired_ci'][0]:.3f}, {r['paired_ci'][1]:.3f}]  n_games {len(r['game_ratios'])}")
        return
    if a.render:
        for f in a.render:
            src = Path(f)
            res = json.loads(src.read_text(encoding="utf-8"))
            src.with_suffix(".md").write_text(report_md(res, src.stem),
                                              encoding="utf-8")
            print(f"rendered {src.with_suffix('.md')}")
        return
    ch = champion()
    champ_spec = a.champion or spec_of(ch["ref"], ch["strategy"], ch["params"], ch.get("runtime", "py"))
    if a.card:
        card = find(a.card)
        params = {**ch["params"], **card.params}
        cand_spec = a.candidate or spec_of(a.ref or f"origin/{card.meta['branch']}", ch["strategy"], params,
                                           ch.get("runtime", "py"))
        label = a.label or card.id
    else:
        if not a.candidate:
            raise SystemExit("--card or --candidate is required")
        cand_spec, label = a.candidate, a.label or "manual"
    research, elite = opponents.pool()
    live_zoo = opponents.zoo()
    cand_spec, champ_spec = opponents.freeze(cand_spec), opponents.freeze(champ_spec)
    scenarios = json.loads(Path(a.scenarios).read_text(encoding="utf-8"))
    if a.only:
        scenarios = [s for s in scenarios if s["name"] in a.only]
    if not scenarios or a.games < 1:
        ap.error("select at least one scenario and one game")
    extras = [opponents.freeze(spec) for spec in ch.get("zoo", [])]
    print(f"candidate {cand_spec}\nchampion  {champ_spec}\nscenarios {[s['name'] for s in scenarios]}", flush=True)
    res = evaluate(cand_spec, champ_spec, extras, scenarios, a.games, a.server, label,
                   research=research, elite=elite, live_zoo=live_zoo, zoo_copies=opponents.zoo_copies(),
                   rule=a.rule)
    res["opponent_pool"] = {"research": research, "elite": elite, "extra": extras, "zoo": live_zoo}
    standard = json.loads((WORKFLOW / "scenarios.json").read_text(encoding="utf-8"))
    if scenarios == standard and a.games >= 4 and not a.champion and not extras:
        roles = {"cand": cand_spec, "champ": champ_spec}
        roles.update({f"opponent:{bot}": bot for bot in [*research, *elite]})
        after, scores = opponents.rank_elite(res["scenarios"], roles, elite)
        res["opponent_update"] = {"before": elite, "after": after, "research": research,
                                  "scores": scores, "finished_ns": time.time_ns()}

    for k, spec in (("candidate_sha", cand_spec), ("champion_sha", champ_spec)):  # reproducibility
        head = spec.split(":", 1)[0]
        res[k] = resolve_ref(head.split("@", 1)[1]) if head.startswith(("py@", "cpp@")) else "working-tree"

    ts = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    out = WORKFLOW / "reports"
    out.mkdir(parents=True, exist_ok=True)
    md = out / f"{label}-{ts}.md"
    md.write_text(report_md(res, label), encoding="utf-8")
    tmp = out / f"{label}-{ts}.tmp"
    tmp.write_text(json.dumps(res, indent=2), encoding="utf-8")
    tmp.replace(tmp.with_suffix(".json"))
    print(report_md(res, label))
    print(f"report -> {md.relative_to(REPO).as_posix()}")
    raise SystemExit({"ACCEPT": 0, "REJECT": 1, "INCONCLUSIVE": 2}[res["decision"]])


if __name__ == "__main__":
    main()
