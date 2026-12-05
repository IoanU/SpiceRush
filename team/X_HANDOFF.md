# X handoff — continue X's work on a new Claude account (2026-12-04)

> Historical (that hand-off was used). Current state: `team/status/X.md` and the status block at the top of
> `team/X_TASKS_1.md`.

The previous X session ran out of tokens. Paste this file as the first prompt of the new X session,
then continue `team/X_TASKS_1.md`.

## Read first
`team/PLAN.md`, `team/WORKFLOW_DECISIONS.md` (all ticked, binding: max 2 forks, everyone integrates,
signals not clock times, FIG figures per task), `team/ADR.md` (full C++ rewrite now; C ABI + ctypes;
main until IOAN_REGELE joins; real-server referee decides), `team/X_TASKS_1.md`, and the newest lines of
`team/status/X.md` and `team/status/MATEI.md` (the truth about progress — read them before anything else).

## State at handoff
| Task | State |
|---|---|
| P0 plan, ADRs, decisions, CI (Ubuntu + Windows green), dashboard | ✅ |
| X4 Las Vegas map generator + Monte Carlo priors (`engine/src/mapgen.cpp`, tests) | ✅ |
| X1 C++ engine core | ✅ `SIGNAL ENGINE_READY` (ABI v2; maps also via `{"generate": seed, "players": n}`, ops `generate_map`, `sample_settings`) |
| X2 C++ live bot runtime (`engine/bot/**`, `spicebot_cpp`) | 85%: reviewed + merged, 8/8 ctest green; left: smoke match vs the real Java server → `SIGNAL LIVE_BOT_READY` |
| X5 real-server parity | not started; toolchain setup was retried in the background (see below) |
| X3 batch runner, X6–X10 | not started (X3 needs X1's `SIGNAL ENGINE_READY`) |

## Gotchas on this laptop
* Corporate TLS proxy: `curl` needs `--ssl-no-revoke`. For `scripts/setup-tools.sh` use a curl config:
  `mkdir -p ~/curlhome && echo ssl-no-revoke > ~/curlhome/.curlrc && CURL_HOME=~/curlhome bash scripts/setup-tools.sh && bash scripts/build-server.sh`
  (check `game-server/target/*.jar` exists; if not, rerun).
* MinGW executables need `-static` (already in `engine/CMakeLists.txt`); build:
  `cmake -S engine -B engine/build -G "MinGW Makefiles" && cmake --build engine/build -j 8 && (cd engine/build && ctest)`.
* `git pull --rebase` may fail with "Cannot rebase onto multiple branches" — use
  `git fetch origin && git rebase origin/main && git push origin HEAD:main`.
* Agents in worktrees leave `.claude/worktrees/` (git-ignored). If an agent branch was pushed but not
  merged, check `git branch -a` / `git log origin/main` before redoing its work.

## Dashboard
`uv run --project bots python team/dashboard.py` → http://127.0.0.1:8090 (live from origin/main every 20 s;
tree by milestone, domain colours, click a task for overview, findings, figures, log; `/map` = replay of a traced
C++ game on the real map with the real numbers, in the pitch-deck style; `team/replay.py` uses scripted traders until
real policies are registered, then `/api/replay?policies=a,b`). Don't spend tokens on it.

## Next steps, in order
1. Pull; X2: smoke match of `spicebot_cpp` vs the real server (needs the toolchain, see gotchas) → `SIGNAL LIVE_BOT_READY`.
2. X3 batch runner → first 5k games → `SIGNAL SHARDS` (MATEI is waiting for data).
3. X5 parity vs the real server, then X6/X9; when the human says the day ends: X10 (`IOAN_REGELE.md`).
