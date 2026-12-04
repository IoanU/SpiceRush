#!/usr/bin/env bash
# Build the reference Go bot to playbot/bot(.exe) (used by `arena` as bot spec "go").
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$SPICERUSH_ROOT/playbot"
out=bot; case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) out=bot.exe;; esac
go build -o "$out" ./cmd/bot
echo "built playbot/$out"
