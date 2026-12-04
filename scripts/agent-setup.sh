#!/usr/bin/env bash
# Prepare THIS machine to run one agent of the loop (workflow/README.md). Agents may run on different
# machines; they communicate only through commits on origin. Run inside a fresh clone:
#   git clone https://github.com/IoanU/SpiceRush.git && cd SpiceRush
#   bash scripts/agent-setup.sh planner|engineer|evaluator
# Does: core.longpaths, portable toolchain (scripts/setup-tools.sh), server jar, Python env, local
# branch agent/<role> tracking origin/main, .agent-role (git-ignored). Idempotent.
set -euo pipefail
role="${1:?role: planner|engineer|evaluator}"
case "$role" in planner) port=8083;; engineer) port=8082;; evaluator) port=8081;;
  *) echo "unknown role $role"; exit 1;; esac
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
git config core.longpaths true
git fetch -q origin
git ls-remote -q origin >/dev/null || { echo "cannot reach origin (auth? path length?)"; exit 1; }
if [ -n "${SPICERUSH_TOOLS_ROOT:-}" ] && [ -d "$SPICERUSH_TOOLS_ROOT/.tools" ]; then
  echo "reusing toolchain from SPICERUSH_TOOLS_ROOT (single-host simulation)"
else bash scripts/setup-tools.sh; fi
source scripts/env.sh
[ -f game-server/target/retail-sim-0.0.1-SNAPSHOT.jar ] || [ -f "$SPICERUSH_TOOLS_ROOT/game-server/target/retail-sim-0.0.1-SNAPSHOT.jar" ] || bash scripts/build-server.sh
(cd bots && uv sync -q)
if git show-ref -q --verify "refs/heads/agent/$role"; then git switch -q "agent/$role"; git rebase -q origin/main
else git switch -q -c "agent/$role" origin/main; fi
git branch -q --set-upstream-to=origin/main "agent/$role"
echo "$role@$(hostname)" > .agent-role
cat <<MSG
agent    : $role@$(hostname)   (branch agent/$role, pushes with: git push origin HEAD:main)
server   : PORT=$port bash scripts/run-server.sh   (http://127.0.0.1:$port; run it in the background)
loop     : open a Claude Code session in $ROOT and run
           /loop Follow workflow/prompts/$role.md for one iteration.
MSG
