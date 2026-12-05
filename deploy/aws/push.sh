#!/usr/bin/env bash
# Ship the engine sources (git-tracked files only) and build Release on the instance.
# Shared small instance: one compile job at a time (JOBS=1, ~1 GB RAM per C++ file) at nice 19.
. "$(dirname "$0")/common.sh"
cd "$ROOT"
git ls-files engine game-server/src/main/resources/config | tar -czf - -T - | "${SSH[@]}" "mkdir -p ~/$REMOTE_DIR && tar -xzf - -C ~/$REMOTE_DIR"
"${SSH[@]}" "cd ~/$REMOTE_DIR && cmake -S engine -B engine/build -DCMAKE_BUILD_TYPE=Release >/dev/null && nice -n 19 cmake --build engine/build -j \${JOBS:-1} --target spicesim 2>&1 | tail -2"
