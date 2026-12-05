#!/usr/bin/env bash
# X24 live check: length_robust (prior 200, no exact length) vs the champion on the real server, long games.
#   bash docs/results/X24/run_live.sh SCENARIO PORT GAMES
set -euo pipefail
cd "$(dirname "$0")/../../../bots"
C=$(python -c "import json;p=json.load(open('../workflow/champion.json'))['params'];p['playing_ticks']=0;p['prior_playing_ticks']=200;print('cpp@HEAD:auction_a1:'+json.dumps(p,separators=(',',':')))")
uv run python -m arena.evaluate --candidate "$C" --scenarios ../docs/results/X24/scenarios_long.json --only "$1" \
  --games "$3" --server "http://127.0.0.1:$2" --label "x24-live-$1" --rule paired
