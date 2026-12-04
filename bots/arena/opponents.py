"""Versioned live opponents and the two best eligible bots from comparable full evaluations."""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
from functools import lru_cache
from pathlib import Path

from arena.match import REPO, resolve_ref

WORKFLOW = REPO / "workflow"


def pinned(spec: str) -> str:
    kind, sep, body = spec.partition(":")
    if "@" not in kind or kind.split("@", 1)[0] not in ("py", "cpp"):
        return spec
    runtime, ref = kind.split("@", 1)
    policy, _, params = body.partition(":")
    settings = json.loads(params or "{}")
    suffix = ":" + json.dumps(settings, sort_keys=True, separators=(",", ":")) if settings else ""
    return f"{runtime}@{resolve_ref(ref)}{sep}{policy}{suffix}"


def freeze(spec: str) -> str:
    runtime, _, body = spec.partition(":")
    if runtime in ("py", "cpp"):
        paths = ["bots"] if runtime == "py" else ["engine", "game-server/src/main/resources/config"]
        dirty = subprocess.check_output(["git", "status", "--porcelain", "--", *paths], cwd=REPO)
        if not dirty:
            spec = f"{runtime}@HEAD:{body}"
    return pinned(spec)


@lru_cache(maxsize=256)
def identity(spec: str) -> tuple:
    """A docs-only commit doesn't create a second copy of the same policy."""
    kind, _, policy = spec.partition(":")
    runtime, _, sha = kind.partition("@")
    if not sha:
        return (spec,)
    paths = ["bots/spicebot"] if runtime == "py" else ["engine", "game-server/src/main/resources/config"]
    trees = subprocess.check_output(["git", "rev-parse", *[f"{sha}:{path}" for path in paths]],
                                    cwd=REPO, text=True).splitlines()
    return (runtime, policy, *trees)


def _available(spec: str) -> bool:
    sha = spec.partition(":")[0].partition("@")[2]
    return subprocess.run(["git", "cat-file", "-e", f"{sha}^{{commit}}"], cwd=REPO,
                          stderr=subprocess.DEVNULL).returncode == 0


def pool(workflow: Path = WORKFLOW) -> tuple[list[str], list[str]]:
    config = json.loads((workflow / "opponents.json").read_text(encoding="utf-8"))
    research = [pinned(f"py@{config['research_ref']}:baseline:" + json.dumps(bot["params"]))
                for bot in config["research"]]
    elite = [pinned(spec) for spec in config["initial_elite"]]
    # Each complete report is its own update. Concurrent or stale results can only
    # replace the incumbents actually tested in that field.
    updates = []
    for path in (workflow / "reports").glob("*.json"):
        report = json.loads(path.read_text(encoding="utf-8"))
        if update := report.get("opponent_update"):
            updates.append((update["finished_ns"], path.name, update))
    for _, _, update in sorted(updates):
        if (update["before"] == elite and update["research"] == research
                and all(_available(bot) for bot in update["after"])):
            elite = update["after"]
    return research, elite


def zoo(workflow: Path = WORKFLOW) -> list[str]:
    """The C++ rival zoo (engine/policies/zoo.cpp) as live opponents, built from a pinned commit."""
    config = json.loads((workflow / "opponents.json").read_text(encoding="utf-8"))
    return [pinned(f"cpp@{config['zoo_ref']}:{name}") for name in config.get("zoo", [])]


def zoo_copies(workflow: Path = WORKFLOW) -> int:
    config = json.loads((workflow / "opponents.json").read_text(encoding="utf-8"))
    return int(config.get("zoo_copies", 1))


def field(research, elite, extras, game, live_zoo=(), seats=8, copies=1):
    # Big games (competition day: 20 seats): `copies` seats of every C++ zoo bot, the two elite and the
    # extras play every game; research bots fill what is left after 4 seats (2 candidate + 2 champion),
    # rotating game to game. With 20 seats, 6 zoo x 2 + 2 elite -> 2 research + 2 + 2.
    # With 8 seats: two rotating research bots, or one research bot + one C++ zoo bot when a zoo is
    # configured. Two elite seats defend their positions.
    elite_ids = {identity(spec) for spec in elite}
    rotation = [spec for spec in research if identity(spec) not in elite_ids]
    fixed = list(live_zoo) * copies + list(elite) + list(extras)
    room = seats - 4 - len(fixed)
    if room >= 0 and seats > 8:
        n = min(room, len(rotation))
        return [rotation[(game * n + i) % len(rotation)] for i in range(n)] + fixed
    if live_zoo:
        panel = [rotation[game % len(rotation)], live_zoo[game % len(live_zoo)]] + list(elite)
    else:
        panel = [rotation[(game + i) % len(rotation)] for i in range(2)] + list(elite)
    panel.extend(extras)
    if len(panel) > 6:
        raise ValueError("The live panel has room for at most two additional opponents")
    return panel


def rank_elite(per, candidates, incumbents):
    """Mean scenario median relative to champion, using only eligible named roles."""
    groups = {}
    for role, spec in candidates.items():
        if spec.startswith(("py@", "cpp@")):
            groups.setdefault(identity(spec), []).append((role, spec))

    scores = {}
    for members in groups.values():
        versions = [spec for _, spec in members]
        representative = next((spec for spec in incumbents if spec in versions), versions[0])
        ratios = []
        for record in per.values():
            samples = [record["panel_stats"][role] for role, _ in members if role in record["panel_stats"]]
            values = [value for sample in samples for value in sample["scores"]]
            if not values or any(sample["errors"] or sample["zero"] for sample in samples):
                break
            ratios.append(statistics.median(values) / max(1, statistics.median(record["champ"])))
        else:
            scores[representative] = statistics.mean(ratios)
    ranked = sorted(scores, key=lambda spec: (-scores[spec], spec not in incumbents, spec))
    selected = {}
    for spec in ranked + incumbents:
        selected.setdefault(identity(spec), spec)
        if len(selected) == 2:
            break
    return list(selected.values()), scores


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bot", help="print the arena spec for a named research bot")
    args = parser.parse_args()
    research, elite = pool()
    config = json.loads((WORKFLOW / "opponents.json").read_text(encoding="utf-8"))
    named = {bot["name"]: spec for bot, spec in zip(config["research"], research)}
    if args.bot:
        if args.bot not in named:
            parser.error("choose from " + ", ".join(named))
        print(named[args.bot])
    else:
        print(json.dumps({"research": named, "elite": elite, "zoo": zoo()}, indent=2))
