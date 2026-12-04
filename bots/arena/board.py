"""Experiment card board for the 3-agent loop (protocol: workflow/README.md).

    uv run python -m arena.board                      # board by status (+ validation)
    uv run python -m arena.board next engineer        # the card this role should take next
    uv run python -m arena.board move C003 building --owner engineer --note "claimed"
    uv run python -m arena.board new "Title" --params '{"x": true}' --priority 2

A card is workflow/cards/<ID>-<slug>.md: a `---` header of `key: value` lines, then free markdown
sections. Only `status`, `owner`, `updated` and the `## Log` section are rewritten by `move`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CARDS = REPO / "workflow" / "cards"

STATUSES = ["proposed", "ready", "building", "built", "evaluating",
            "accepted", "rejected", "inconclusive", "closed"]
# role -> (statuses it takes as input, status it claims into)
ROLE_INPUT = {
    "planner": (["accepted", "rejected", "inconclusive", "proposed"], None),
    "engineer": (["ready"], "building"),
    "evaluator": (["built"], "evaluating"),
}
ALLOWED = {  # status -> statuses it may move to (and which role does it)
    "proposed": {"ready": "planner", "closed": "planner"},
    "ready": {"building": "engineer", "closed": "planner"},
    # planner may also reset a stale claim (machine died): building -> ready, evaluating -> built
    "building": {"built": "engineer", "ready": "engineer|planner"},
    "built": {"evaluating": "evaluator", "ready": "evaluator"},
    "evaluating": {"accepted": "evaluator", "rejected": "evaluator", "inconclusive": "evaluator",
                   "built": "evaluator|planner", "ready": "evaluator"},  # ready: no merge / red tests
    "accepted": {"closed": "planner"},
    "rejected": {"closed": "planner", "ready": "planner"},
    "inconclusive": {"closed": "planner", "built": "planner", "ready": "planner"},
    "closed": {},
}
REQUIRED = ["id", "title", "status", "owner", "branch", "params", "priority"]
STALE_HOURS = 3.0  # a building/evaluating claim older than this may be reset by the planner


def utc_stamp() -> str:
    """Agents run on different machines/time zones: all card times are UTC."""
    return time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime())


def agent_id(role: str) -> str:
    """role@machine from .agent-role (written by scripts/agent-setup.sh), else role@hostname."""
    f = REPO / ".agent-role"
    if f.exists():
        return f.read_text(encoding="utf-8").strip()
    import socket
    return f"{role}@{socket.gethostname()}"


def age_hours(card: "Card") -> float | None:
    u = card.meta.get("updated", "")
    try:
        t = time.strptime(u, "%Y-%m-%dT%H:%MZ")
    except ValueError:
        return None
    import calendar
    return (time.time() - calendar.timegm(t)) / 3600


@dataclass
class Card:
    path: Path
    meta: dict
    body: str

    @property
    def id(self) -> str:
        return self.meta["id"]

    @property
    def status(self) -> str:
        return self.meta["status"]

    @property
    def params(self) -> dict:
        return json.loads(self.meta.get("params") or "{}")

    @property
    def priority(self) -> int:
        return int(self.meta.get("priority") or 9)


def parse(path: Path) -> Card:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n(.*)$", text, re.S)
    if not m:
        raise ValueError(f"{path.name}: missing --- header")
    meta = {}
    for line in m.group(1).splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            k, _, v = line.partition(":")
            meta[k.strip()] = v.split(" #", 1)[0].strip()
    return Card(path, meta, m.group(2))


def write(card: Card) -> None:
    head = "\n".join(f"{k}: {v}" for k, v in card.meta.items())
    card.path.write_text(f"---\n{head}\n---\n{card.body}", encoding="utf-8")


def load_all() -> list[Card]:
    return [parse(p) for p in sorted(CARDS.glob("C*.md"))]


def validate(cards: list[Card]) -> list[str]:
    errs, seen = [], set()
    for c in cards:
        for k in REQUIRED:
            if k not in c.meta:
                errs.append(f"{c.path.name}: missing '{k}'")
        if c.meta.get("status") not in STATUSES:
            errs.append(f"{c.path.name}: bad status {c.meta.get('status')!r}")
        try:
            c.params
        except json.JSONDecodeError as e:
            errs.append(f"{c.path.name}: params is not JSON ({e})")
        if c.meta.get("id") in seen:
            errs.append(f"duplicate id {c.meta.get('id')}")
        seen.add(c.meta.get("id"))
        if not c.path.name.startswith(str(c.meta.get("id"))):
            errs.append(f"{c.path.name}: file name must start with its id")
    return errs


def find(card_id: str) -> Card:
    for c in load_all():
        if c.id == card_id:
            return c
    raise SystemExit(f"no card {card_id}")


def next_for(role: str) -> Card | None:
    inputs, _ = ROLE_INPUT[role]
    if role == "planner":
        stale = [c for c in load_all() if c.status in ("building", "evaluating")
                 and (age_hours(c) or 0) > STALE_HOURS]
        if stale:
            return stale[0]
    cands = [c for c in load_all() if c.status in inputs]
    # planner: results first (they unblock new decisions), then proposals
    cands.sort(key=lambda c: (inputs.index(c.status), c.priority, c.id))
    return cands[0] if cands else None


def move(card_id: str, status: str, owner: str | None, note: str, role: str | None) -> Card:
    c = find(card_id)
    allowed = ALLOWED[c.status]
    if status not in allowed:
        raise SystemExit(f"{card_id}: {c.status} -> {status} not allowed (allowed: {sorted(allowed)})")
    if role and role not in allowed[status].split("|"):
        raise SystemExit(f"{card_id}: {c.status} -> {status} belongs to the {allowed[status]}, not {role}")
    if owner is None and role:
        owner = agent_id(role)
    stamp = utc_stamp()
    c.meta["status"] = status
    if owner is not None:
        c.meta["owner"] = owner
    c.meta["updated"] = stamp
    line = f"- {stamp} {owner or role or '?'}: {c.meta.get('status')}" + (f" — {note}" if note else "")
    if "## Log" not in c.body:
        c.body = c.body.rstrip() + "\n\n## Log\n"
    c.body = c.body.rstrip() + "\n" + line + "\n"
    write(c)
    return c


def new(title: str, params: str, priority: int) -> Card:
    ids = [int(c.id[1:]) for c in load_all() if re.fullmatch(r"C\d+", c.id)]
    cid = f"C{(max(ids) + 1) if ids else 1:03d}"
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40]
    json.loads(params)
    template = (CARDS.parent / "card-template.md").read_text(encoding="utf-8")
    c = Card(CARDS / f"{cid}-{slug}.md", {}, "")
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n(.*)$", template, re.S)
    c.body = m.group(2)
    c.meta = {"id": cid, "title": title, "status": "proposed", "owner": "-", "branch": f"exp/{cid}",
              "params": params, "priority": str(priority), "updated": utc_stamp()}
    write(c)
    return c


def show() -> int:
    cards = load_all()
    errs = validate(cards)
    for st in STATUSES:
        group = sorted((c for c in cards if c.status == st), key=lambda c: (c.priority, c.id))
        if group:
            print(f"[{st}]")
            for c in group:
                age = age_hours(c)
                stale = (c.status in ("building", "evaluating") and age is not None and age > STALE_HOURS)
                print(f"  {c.id} p{c.priority} {c.meta.get('title')}  (owner {c.meta.get('owner')}, "
                      f"updated {c.meta.get('updated')}, branch {c.meta.get('branch')}, params {c.meta.get('params')})"
                      + ("  << STALE CLAIM: planner may reset" if stale else ""))
    for e in errs:
        print("INVALID:", e)
    return 1 if errs else 0


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="arena.board")
    sub = ap.add_subparsers(dest="cmd")
    n = sub.add_parser("next"); n.add_argument("role", choices=list(ROLE_INPUT))
    m = sub.add_parser("move"); m.add_argument("id"); m.add_argument("status", choices=STATUSES)
    m.add_argument("--owner"); m.add_argument("--note", default=""); m.add_argument("--role", choices=list(ROLE_INPUT))
    c = sub.add_parser("new"); c.add_argument("title"); c.add_argument("--params", default="{}")
    c.add_argument("--priority", type=int, default=5)
    a = ap.parse_args(argv)
    if a.cmd == "next":
        card = next_for(a.role)
        print(card.path.relative_to(REPO).as_posix() if card else "NONE")
    elif a.cmd == "move":
        card = move(a.id, a.status, a.owner, a.note, a.role)
        print(f"{card.id} -> {card.status}")
    elif a.cmd == "new":
        card = new(a.title, a.params, a.priority)
        print(card.path.relative_to(REPO).as_posix())
    else:
        sys.exit(show())


if __name__ == "__main__":
    main()
