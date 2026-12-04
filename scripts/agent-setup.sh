#!/usr/bin/env bash
# Create (or refresh) the working copy of one loop agent (workflow/README.md):
#   bash scripts/agent-setup.sh planner|engineer|evaluator [parent-dir]
# -> git worktree <parent-dir>/SpiceRush-<role> on local branch agent/<role> (tracking origin/main),
#    Python env synced, server port printed. Shares .tools/ and the server jar with this checkout.
set -euo pipefail
role="${1:?role: planner|engineer|evaluator}"
case "$role" in planner) port=8083;; engineer) port=8082;; evaluator) port=8081;;
  *) echo "unknown role $role"; exit 1;; esac
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PARENT="${2:-$(dirname "$ROOT")}"
WT="$PARENT/SpiceRush-$role"
git -C "$ROOT" config core.longpaths true
git -C "$ROOT" fetch -q origin
if [ ! -d "$WT" ]; then
  git -C "$ROOT" worktree add -q -B "agent/$role" "$WT" origin/main
else
  git -C "$WT" switch -q "agent/$role" && git -C "$WT" rebase -q origin/main
fi
git -C "$WT" branch -q --set-upstream-to=origin/main "agent/$role"
source "$ROOT/scripts/env.sh"
(cd "$WT/bots" && uv sync -q)
echo "worktree : $WT  (branch agent/$role)"
echo "server   : PORT=$port bash scripts/run-server.sh   (http://127.0.0.1:$port)"
echo "loop     : open a Claude Code session in $WT and run:"
echo "           /loop Follow workflow/prompts/$role.md for one iteration."
