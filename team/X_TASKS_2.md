# X_TASKS_2 — run the final checks, then ship (2026-12-05)

> Paste this whole file as the first prompt of the next X Claude session (repo root = SpiceRush clone).
> Same rules as `team/X_TASKS_1.md` (status protocol, signals, FIG per task, never push to `upstream`,
> never `--force`, no secrets, ask the humans for champion / ADR / installs). Read first: the newest lines of
> `team/status/*.md`, `docs/research/REVIEW_AND_AWS_PLAN.md`, `team/AWS_SETUP.md` §7, `team/COMPETITION_DAY.md`.

## 0. Where we are
* **Champion = combo A** (`workflow/champion.json`, C++ `auction_a1`). Not switched: the user wants a less
  luck-based, much larger test first (X19).
* **Candidates:**
  * A+2 = discount 5 from 250 ticks + supplier-price cap 6;
  * A-disc = discount only.
* **Evidence so far:**
  * Final-like simulator (20 teams, generated maps), fresh seeds: A+2 vs A ×1.169 [1.159, 1.182] at 500 ticks.
  * Real-server referee: inconclusive. The A-disc 50-tick scenario was a test of the champion against itself
    (identical code path), and it still showed −6%.
  * Map page's paired test (20 games, organizers' default map, 8 teams, 500 ticks): A-disc ×0.968
    [0.926, 0.988]. The gain depends on the field, so this must be settled before any switch.
* **Organizers' changes:**
  * `zones[].storeIds` in `GET /game/state` (merged; both bots use it; live-checked on a server rebuilt from
    the new source).
  * Games are ~500 ticks and may differ per match.
* **Done this session:**
  * HTTPS tunnel; crash fix verified.
  * Review + audit (corrections applied).
  * Deck (`deck/`, 14 slides, every number from repo files), `docs/DESIGN_RECORD.md`, `SHOWROOM.html`.
  * Dashboard `/deck` (scrollable presentation) and `/map` (journey, every idea, watch a game).
  * AWS job generator + trader-safe scripts.

## 1. Priority queue
1. **X19 — the deciding test (needs AWS).**
   * Unblock I4: the user adds the hotspot IP to the instance's security group (`team/AWS_SETUP.md` §7).
   * Then run `status.sh` → `setup.sh` → `push.sh` → `run.sh deploy/aws/jobs/x19-paired-500.json` and
     `x19-paired-mc`, plus the `len-*` sweep.
   * Gate: `uv run python -m learn.gates data/aws/<job> A_disc A --base baseline` (also A_plus2).
   * **Also on the default map with 8 teams** (the field where A-disc lost): add a job with
     `"map": "default"`-style settings and our 7 `workflow/opponents.json` rivals.
   * Switch only if the CI low is > 1 at 500 ticks AND there is no significant loss in any field or length.
     The humans approve the switch.
2. **Real-server confirmation on the rebuilt server.**
   * Run the referee on a server built from the new source (`zones[].storeIds`). The champion's auction
     now takes its full-topology branch live, so earlier real-server results used the other branch.
   * At least 8 games per scenario, paired per game (see MATEI item 2 for the rule fix).
3. **X17 — simulator speed** (fork running).
   * Merge only optimizations that give identical results, verified by byte-identical shards plus ctest
     and pytest.
   * Warm start stays behind a param (default off) until the gate passes.
4. **X15 — findings + final analysis.**
   * Fold in the X19 results, then regenerate the deck (`cd deck && node build_deck.js`) and the previews
     (`powershell -File deck/render_preview.ps1`, then build again).
   * The deck and `/deck` update from the data automatically.
5. **X10 — handoff for IOAN_REGELE** (`team/X_HANDOFF.md`): how to run the champion, the tunnel, the
   dashboard and the deck build.
6. **Competition day** (`team/COMPETITION_DAY.md`): freeze `champion.json`, run the preflight, and use
   `run-champion.sh`. HTTPS is handled automatically.

## 2. Old X_TASKS_1 points — still needed?
| # | Point | State |
|---|---|---|
| 1 | Engine core | done (X5 parity 784/784) |
| 2 | C++ live bot | done (+ crash fix, HTTPS tunnel, storeIds) |
| 3 | Batch runner + C ABI | done (X3) |
| 4 | Las Vegas map generator | done (Ioan later moved the priors to normal distributions, 450–550 ticks) |
| 5 | Real-server parity | done (X5) |
| 6 | Feed MATEI's work into runs | done (loops 1–4; MATEI's models not shipped: A3 tied A1) |
| 7 | Viz (B6/X7) | done: `/map` remake merged |
| 8 | Deck skeleton (B7/X8) | done: `deck/` + `/deck` |
| — | Integration duties | ongoing (pull, test, merge every item) |

## 3. Things not to redo
* Compiler flags (LTO/PGO/`-march`): measured, 0% gain.
* Network latency work: the bot runs on another machine; the user said not to.
* The referee's unpaired-median 3% veto: it rejects on noise. Use paired per-game ratios instead.
