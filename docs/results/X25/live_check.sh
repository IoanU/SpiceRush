#!/usr/bin/env bash
# X25 live sanity game on :8086: 4 after_bid (length_robust + rr_lambda 1 + stock_buffer_frac 0.02),
# 4 length_robust, 4 champion, 8 zoo; final20 map, 500 ticks at 500 ms. Usage: live_check.sh <label> [map]
set -euo pipefail
cd "$(dirname "$0")/../../bots"
LABEL="$1"; MAP="${2:-final20-s1}"
export SPICE_CPPBOT_BIN="$(cd .. && pwd)/engine/build-x25b/spicebot_cpp.exe"
P() { uv run python -c "import json,sys;c=json.load(open('../workflow/champion.json'));p=c['params'];p.update(json.loads(sys.argv[1]));print(json.dumps(p,separators=(',',':')))" "$1"; }
CH=$(P '{}')
LR=$(P '{"playing_ticks":0,"prior_playing_ticks":200}')
AB=$(P '{"playing_ticks":0,"prior_playing_ticks":200,"rr_lambda":1.0,"stock_buffer_frac":0.02}')
B=()
for i in 1 2 3 4; do B+=("cpp:auction_a1:$AB" "cpp:auction_a1:$LR" "cpp:auction_a1:$CH"); done
B+=(cpp:zoo_aggressive cpp:zoo_aggressive cpp:zoo_aggressive cpp:zoo_aggressive cpp:zoo_passive cpp:zoo_passive cpp:baseline cpp:baseline)
uv run python -m arena.match --server http://127.0.0.1:8086 --ticks 500 --tick-ms 500 --round-s 2 \
  --game-json '{"auctionMaxStoresPerTeam":2}' --label "$LABEL" --map "../workflow/maps/$MAP.zip" --bots "${B[@]}"
