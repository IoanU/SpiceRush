#!/usr/bin/env bash
# X25 live check: after_bid vs length_robust on the real server (paired referee).  bash docs/results/X25/run_live.sh PORT GAMES
set -euo pipefail
cd "$(dirname "$0")/../../../bots"
spec() { python -c "import json,sys;p=json.load(open('../workflow/champion.json'))['params'];p.update(json.load(open('../workflow/candidates/'+sys.argv[1]+'.json'))['params']);print('cpp@HEAD:auction_a1:'+json.dumps(p,separators=(',',':')))" "$1"; }
uv run python -m arena.evaluate --candidate "$(spec after_bid)" --champion "$(spec length_robust)" \
  --scenarios ../docs/results/X24/scenarios_long.json --only final-500 --games "$2" \
  --server "http://127.0.0.1:$1" --label x25-live-after_bid --rule paired
