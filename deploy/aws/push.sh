#!/usr/bin/env bash
# Ship the engine sources (git-tracked files only) and build Release on the instance.
. "$(dirname "$0")/common.sh"
cd "$ROOT"
git ls-files engine | tar -czf - -T - | "${SSH[@]}" "mkdir -p ~/$REMOTE_DIR && tar -xzf - -C ~/$REMOTE_DIR"
"${SSH[@]}" "cd ~/$REMOTE_DIR && cmake -S engine -B engine/build -DCMAKE_BUILD_TYPE=Release >/dev/null && cmake --build engine/build -j \$(nproc) --target spicesim 2>&1 | tail -2"
