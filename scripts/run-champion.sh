#!/usr/bin/env bash
# Run the current champion (workflow/champion.json: params on top of the checked-out code) against
# a server. For the competition: check out the champion's ref first (git switch main && git pull).
#   bash scripts/run-champion.sh --server https://PROD --api-key KEY [--display-name NAME] [...]
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$SPICERUSH_ROOT/bots"
read -r STRATEGY PARAMS < <(uv run python -c "import json;c=json.load(open('../workflow/champion.json'));print(c['strategy'], json.dumps(c['params'],separators=(',',':')))")
mkdir -p ../runs/live
exec uv run python -m spicebot --strategy "$STRATEGY" --params "$PARAMS" --log-dir ../runs/live "$@"
