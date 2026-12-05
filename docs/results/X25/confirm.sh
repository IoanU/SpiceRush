#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/../../bots"
export SPICESIM_LIB="$(cd .. && pwd)/engine/build-x25b/spicesim.dll"
O=../data/x25/confirm_results.jsonl
uv run python -m learn.after_bid_lab ../data/x25/c1.json --games 2000 --fields team,mix,zoo,clone18 --ticks 500 --start 20000000 --workers 18 --out $O
uv run python -m learn.after_bid_lab ../data/x25/c2.json --games 2000 --fields team,mix,zoo,clone18 --ticks 500 --start 20000000 --workers 18 --base champion --out $O
uv run python -m learn.after_bid_lab ../data/x25/c2.json --games 500 --fields team,mix,zoo,clone18 --ticks 300,600 --start 23000000 --workers 18 --out $O
