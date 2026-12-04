#!/usr/bin/env bash
# Copy a batch's shards + manifest back to data/aws/NAME. Usage: bash deploy/aws/pull.sh NAME
. "$(dirname "$0")/common.sh"
NAME="$1"; mkdir -p "$ROOT/data/aws/$NAME"
"${SSH[@]}" "cd ~/$REMOTE_DIR/data/$NAME && tar -czf - ." | tar -xzf - -C "$ROOT/data/aws/$NAME"
python -c "import json,sys;m=json.load(open(sys.argv[1]));print({k:m[k] for k in m if k!='config'})" "$ROOT/data/aws/$NAME/manifest.json" 2>/dev/null || ls "$ROOT/data/aws/$NAME"
