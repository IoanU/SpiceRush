#!/usr/bin/env bash
# Run the game server with the `local` profile (in-memory H2: EVERY restart is a clean slate).
# Loopback only. Admin secret: changeme-local. Ctrl+C to stop.
#   PORT=8081 bash scripts/run-server.sh     # one server per agent (workflow/README.md): 8081 evaluator,
#                                            # 8082 engineer, 8083 planner; default 8080 for humans
# Logs: runs/server-<port>/server.out (+ logs/game-server.log there).
set -euo pipefail
source "$(dirname "$0")/env.sh"
PORT="${PORT:-8080}"
JAR="$SPICERUSH_ROOT/game-server/target/retail-sim-0.0.1-SNAPSHOT.jar"
# a worktree reuses the main checkout's jar if it has none (game-server/ is not changed by agents)
[ -f "$JAR" ] || [ ! -f "$SPICERUSH_TOOLS_ROOT/game-server/target/retail-sim-0.0.1-SNAPSHOT.jar" ] || JAR="$SPICERUSH_TOOLS_ROOT/game-server/target/retail-sim-0.0.1-SNAPSHOT.jar"
[ -f "$JAR" ] || bash "$(dirname "$0")/build-server.sh"
mkdir -p "$SPICERUSH_ROOT/runs/server-$PORT"; cd "$SPICERUSH_ROOT/runs/server-$PORT"
if command -v cygpath >/dev/null 2>&1; then JAR="$(cygpath -w "$JAR")"; fi
# management.server.port is pinned to 8080 in application.yml: move it with the server port.
java -jar "$JAR" --spring.profiles.active=local --server.port="$PORT" --management.server.port="$PORT" "$@" 2>&1 | tee server.out
