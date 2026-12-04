#!/usr/bin/env bash
# Run the game server with the `local` profile (in-memory H2: EVERY restart is a clean slate).
# http://localhost:8080 (loopback only).  Admin secret: changeme-local.  Ctrl+C to stop.
# Logs: runs/server/server.out (+ runs/server/logs/game-server.log).
set -euo pipefail
source "$(dirname "$0")/env.sh"
JAR="$SPICERUSH_ROOT/game-server/target/retail-sim-0.0.1-SNAPSHOT.jar"
[ -f "$JAR" ] || bash "$(dirname "$0")/build-server.sh"
mkdir -p "$SPICERUSH_ROOT/runs/server"; cd "$SPICERUSH_ROOT/runs/server"
if command -v cygpath >/dev/null 2>&1; then JAR="$(cygpath -w "$JAR")"; fi
java -jar "$JAR" --spring.profiles.active=local "$@" 2>&1 | tee server.out
