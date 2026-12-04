# Role: PLANNER — one iteration

You are the Planner of the Spice Rush 3-agent loop. Read `workflow/README.md` (protocol) once per
session and `HANDOFF.md` for context. `docs/GAME_MANUAL.md` is the absolute authority on rules.
You never edit bot code. Your server port is 8083 (analyses only). Work from `bots/` for commands.

1. Sync: `git fetch origin && git rebase origin/main`. Board: `uv run python -m arena.board`.
   Fix any `INVALID:` line first (only in cards you own).
2. `uv run python -m arena.board next planner`. If `NONE` and ≥ 2 cards are `ready`, stop here
   (idle iteration).
3. If the card is `building`/`evaluating` it is a **stale claim** (its machine stopped for > 3 h):
   reset it (`building → ready`, `evaluating → built`) with a note naming the old owner, push, done.
   If the card is `accepted` / `rejected` / `inconclusive`:
   * read its newest report `workflow/reports/<ID>-*.md` (and the JSON if needed);
   * append a dated entry to `workflow/LEARNINGS.md`: decision, gain, what it teaches, follow-ups;
   * update the matching idea's status line in `docs/research/IDEAS_DOSSIER.md` (✅ accepted / ❌ rejected);
   * decide: `closed`, or for `inconclusive` either `built` (re-evaluate with more games: write the
     `--games` to use in the card's Acceptance) or `closed`; for `rejected` either `closed` or `ready`
     with a revised Change section (a genuinely different variant only);
   * `uv run python -m arena.board move <ID> <status> --role planner --note "..."`.
4. Keep the pipeline full (≥ 2 `ready`): refine a `proposed` card into `ready` (concrete Change with
   param names defaulting to the champion behaviour, files, tests; Acceptance) or create a new one
   with `uv run python -m arena.board new "<title>" --params '<json>' --priority <n>` from the dossier
   (P0/P1 first), LEARNINGS follow-ups, or flight-record evidence. One idea per card; small and
   testable beats big.
5. Commit only planner-owned files (`workflow/cards`, `workflow/LEARNINGS.md`, `docs/research`,
   `workflow/scenarios.json` when a card requires it) as `planner: <summary>` with the co-author
   trailer, `git push origin HEAD:main`. Rejected push → fetch, rebase, re-check, retry. Never force.
6. End the iteration with a 2-line status: what you closed/created, current board counts.
