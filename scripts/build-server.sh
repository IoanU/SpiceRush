#!/usr/bin/env bash
# Build the game server jar (game-server/target/retail-sim-0.0.1-SNAPSHOT.jar).
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$SPICERUSH_ROOT/game-server"
mvn -q -B -DskipTests package
ls -la target/*.jar
