#!/usr/bin/env bash
# X25 live diagnostic game on the private :8086 server: 4 champion, 4 length_robust, 4 C++ baseline, 8 zoo,
# final20-s1, 500 ticks, flight records on. Usage: bash data/x25/live_diag.sh <label> [map]
set -euo pipefail
cd "$(dirname "$0")/../../bots"
LABEL="$1"; MAP="${2:-final20-s1}"
export SPICE_CPPBOT_BIN="$(cd .. && pwd)/engine/build-x25/spicebot_cpp.exe"
CH=$(uv run python -c "import json;c=json.load(open('../workflow/champion.json'));print(json.dumps(c['params'],separators=(',',':')))")
LR=$(uv run python -c "import json;c=json.load(open('../workflow/champion.json'));p=c['params'];p.update({'playing_ticks':0,'prior_playing_ticks':200});print(json.dumps(p,separators=(',',':')))")
B=()
for i in 1 2 3 4; do B+=("cpp:auction_a1:$CH" "cpp:auction_a1:$LR" "cpp:baseline"); done
B+=(cpp:zoo_aggressive cpp:zoo_aggressive cpp:zoo_aggressive cpp:zoo_aggressive cpp:zoo_passive cpp:zoo_passive cpp:zoo_premium cpp:zoo_premium)
uv run python -m arena.match --server http://127.0.0.1:8086 --ticks 500 --tick-ms 500 --round-s 2 \
  --game-json '{"auctionMaxStoresPerTeam":2}' --label "$LABEL" --map "../workflow/maps/$MAP.zip" --bots "${B[@]}"
curl --noproxy '*' -s -H "X-Admin-Secret: changeme-local" http://127.0.0.1:8086/admin/simulator/snapshot > "../data/x25/snap_$LABEL.json" || true
