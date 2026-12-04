# 3-agent improvement loop

Three agents improve the bot continuously and in parallel — **typically on three different
machines** — and talk to each other **only through commits** on `origin` (the private repo): the
experiment cards in `workflow/cards/`, the branches `exp/<ID>`, the reports and `champion.json`.
There is no other channel: whatever an agent wants the others to know goes into a commit. Every change to the
competition bot is a hypothesis that must beat the current **champion** on the real game server
under hidden settings before it lands.

```
            ┌──────────── proposes / refines cards ◄──── reads reports, writes LEARNINGS ───┐
            ▼                                                                               │
   PLANNER ──ready──► ENGINEER ──built (branch exp/Cxxx)──► EVALUATOR ──accepted/rejected/──┘
   (port 8083)        (port 8082)                           (port 8081)   inconclusive
                      implements behind a param             arena.evaluate vs champion,
                      tests + smoke match                   merges + updates champion.json
```

## Roles

| Role | Takes cards in | Moves them to | Writes (and nobody else does) | Never touches |
|---|---|---|---|---|
| **Planner** | `accepted`, `rejected`, `inconclusive` (first), then `proposed` | `closed` / back to `ready` or `built` (more games); `proposed → ready` | new cards, card Hypothesis/Acceptance, `workflow/LEARNINGS.md`, `docs/research/*`, `workflow/scenarios.json` (via a card) | bot code |
| **Engineer** | `ready` (lowest priority number first) | `building` → `built` | branch `exp/<ID>`: code under `bots/`, tests; card Notes | `main`, `workflow/champion.json`, reports |
| **Evaluator** | `built` | `evaluating` → `accepted` / `rejected` / `inconclusive` (or back to `ready` if the branch does not merge) | `workflow/reports/*`, merges `exp/<ID>` into `main`, `workflow/champion.json` | card Hypothesis, decision constants (only via a card) |

`python -m arena.board next <role>` prints the card a role should take; `python -m arena.board move
<ID> <status> --role <role> --owner <role> --note "..."` enforces the state machine (`ALLOWED` in
`bots/arena/board.py`).

## State machine

```
proposed ─► ready ─► building ─► built ─► evaluating ─► accepted ─► closed
   │          ▲          │                  │   ▲           rejected ─► closed | ready
   └─► closed │          └─► ready          │   └ built     inconclusive ─► closed | built | ready
              └──────────── (evaluator: branch does not merge / tests fail) ◄┘
```

## One iteration of each agent (what `/loop` repeats)

Common start: `git fetch origin && git rebase origin/main` on the role's local branch
(`agent/<role>`), make sure the role's server answers `GET /health` on its port (else start
`PORT=<port> bash scripts/run-server.sh` in the background), `cd bots && uv run pytest -q` green.
If `arena.board next <role>` prints `NONE`, end the iteration immediately (idle).

* **Planner** (`workflow/prompts/planner.md`): for a finished card read its report
  (`workflow/reports/<ID>-*.md`), append the conclusion to `workflow/LEARNINGS.md`, update the
  dossier status line, then `closed` (or re-queue with a reason). Keep ≥ 2 cards `ready`: refine
  `proposed` ones or write new ones from `docs/research/IDEAS_DOSSIER.md` / LEARNINGS
  (`arena.board new`). Push to `main`.
* **Engineer** (`workflow/prompts/engineer.md`): claim (`ready → building`, push to `main` first —
  the push is the lock), `git switch -c exp/<ID> origin/main` (or rebase the existing branch),
  implement **behind the card params, defaults = champion behaviour bit-for-bit**, add unit tests,
  `pytest`, one smoke match on port 8082 with the param on (no tracebacks, ≥ 1 store), push the
  branch, then `building → built` on `main`.
* **Evaluator** (`workflow/prompts/evaluator.md`): claim (`built → evaluating`, push), `git fetch`,
  `uv run python -m arena.evaluate --card <ID> --server http://127.0.0.1:8081`. ACCEPT → merge
  `origin/exp/<ID>` into main (`--no-ff`), `pytest`, add the card params to `champion.json` (+ a
  history entry), commit report + card `accepted`, push. REJECT / INCONCLUSIVE → commit report +
  card status, push (no merge). Merge conflict or red tests → card back to `ready` with a note.

## Rules that keep three agents from colliding

1. **One writer per file family** (table above). Card files are edited only by the role that owns
   the current transition, through `arena.board move`.
2. **The push is the lock.** Claim = status change committed and pushed to `main`. If the push is
   rejected: `git fetch && git rebase origin/main`; if the card is no longer in your input state,
   someone else has it — drop it and pick the next one. Never `--force`.
3. **Only the evaluator merges code into `main`.** The engineer only pushes `exp/*` branches.
4. **Defaults never change behaviour.** Every new behaviour is a param defaulting to the champion's
   behaviour; the champion is `workflow/champion.json` = `ref` + `runtime` (`cpp` = `spicebot_cpp`, `py` =
   `spicebot`) + `strategy` + `params` (accepted params accumulate there). Currently the C++ bot with
   `auction_a1`. Competition runs use the champion: `scripts/run-champion.sh`.
5. **Own clone, own toolchain, own server per agent.** One clone per agent (normally one per
   machine; `scripts/agent-setup.sh <role>`), its own local game server on the role's port
   (evaluator 8081, engineer 8082, planner 8083 — distinct so two roles can also share a machine;
   8080 stays free for humans). Never run two matches on one server at once (`arena.match` cancels
   running games). Evaluations are comparable across machines only through `arena.evaluate`
   (candidate and champion always play in the *same* games on the *same* machine).
6. **No silent rule changes.** `GAME_MANUAL.md` is the authority. The game rules in `game-server/`, the manual,
   the decision constants in `arena/evaluate.py` and `scenarios.json` change only through a card. (The local
   Simulation Dashboard — `/simulator`, `/admin/simulator/*`, `SimulationClock`, `BotLauncher` — is tooling:
   `local` profile only, inert unless a person uses it, never part of an evaluation.)
7. **Never push to `upstream`** (organizers' repo). Only local demo keys/secrets in code.
8. Commit messages: `<ID>: <what>` and the repo's co-author trailer.
9. **Identity and time.** Owners are `role@machine` (from `.agent-role`); all card times are UTC.
   A `building`/`evaluating` claim not updated for 3 h is flagged `STALE` by `arena.board`; the
   planner resets it (`building → ready`, `evaluating → built`) so a dead machine never blocks the
   loop. Before starting long work, re-check after `git fetch` that the card is still yours.

## Starting the loop (one machine per agent)

Each machine needs: git, bash (Git Bash on Windows; Linux x64 also supported by the setup), curl,
internet, and push access to the private repo (add the other machines' GitHub accounts as
collaborators, or sign in with an account that has access: `gh auth login` / git credentials).
On Windows keep the clone at a short path (e.g. `C:\dev\SpiceRush`): very deep folders hit the
260-character limit (`'$GIT_DIR' too big` on push).

```bash
git clone https://github.com/IoanU/SpiceRush.git && cd SpiceRush
bash scripts/agent-setup.sh planner      # on machine 1  (engineer on machine 2, evaluator on machine 3)
PORT=8083 bash scripts/run-server.sh &   # the role's port, printed by agent-setup
```

Open a Claude Code session in that clone and run:
`/loop Follow workflow/prompts/<role>.md for one iteration.` (no interval = self-paced; idle
iterations end immediately and wake later — the wake interval is the loop's "message latency"). The `.claude/agents/spice-*.md` definitions let a
single session run the same roles as subagents instead (sequential mode, e.g. for a quick cycle).

Stop: tell each session to stop its loop, or leave no `ready`/`built` cards. Before the
competition: freeze — evaluator stops merging; `scripts/run-champion.sh` runs the champion.

## Live opponent pool

From `bots/`, run `python -m arena.opponents` to see the current field. Every standard game has **20 seats on a 40-store map** (`workflow/maps/final20-s*.zip`), like competition day: two seats of every C++ zoo bot (`zoo_copies`; `engine/policies/zoo.cpp`, built from the pinned `zoo_ref`) and the two defending elite play every game, two research profiles rotate, and candidate and champion get 2 + 2 seats. All scenarios follow `docs/RULES_UPDATE.md` (SEQUENTIAL only, max 2 stores per team, 20 teams). Definitions and research provenance are in `workflow/opponents.json`. Use `python -m arena.opponents --bot cash_guard` to get an individual bot spec. Seats shift by four team slots from one game to the next, so in a standard four-game scenario the candidate and champion seats each visit eight different team slots.

The four committed maps were built by `python -m arena.maps` with the generator as it was on 2026-12-04. Since 2026-12-05 the generator draws its parameters per map from normal priors (`engine/src/mapgen.cpp`), so re-running `arena.maps` now produces different maps; rebuild them only together with a fresh referee baseline.

Full evaluations with the configured champion produce a ranked `opponent_update` in the JSON report. Subsequent evaluations replay matching updates in completion order; partial scenarios and diagnostics do not replace the field. Ranking uses the mean of per-scenario median scores relative to the champion, excluding versions with errors, missing finish logs or zero-store seats. Published reports and reachable Git commits let teammates reproduce the pool. Historical champion-vs-candidate results used a different field; compare within each report. See the [skill](../.agents/skills/spicerush-bot-development/SKILL.md) for commands.
