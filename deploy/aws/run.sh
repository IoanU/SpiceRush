#!/usr/bin/env bash
# Start a batch in tmux on the instance (survives ssh drops; resumable shards).
#   bash deploy/aws/run.sh CONFIG.json NAME     -> remote ~/spicerush/data/NAME
# Shared instance (paper traders): lowest CPU priority (nice 19, idle I/O) and THREADS sim threads
# (default: instance CPUs - 1, at least 1). Override: THREADS=8 bash deploy/aws/run.sh ...
. "$(dirname "$0")/common.sh"
CFG="$1"; NAME="$2"
N=$("${SSH[@]}" nproc)
T="${THREADS:-$(( N > 1 ? N - 1 : 1 ))}"
TMP="$(mktemp)"; python -c "import json,sys; c=json.load(open(sys.argv[1])); c['threads']=int(sys.argv[2]); json.dump(c,open(sys.argv[3],'w'))" "$CFG" "$T" "$TMP"
"${SSH[@]}" "mkdir -p ~/$REMOTE_DIR/data/$NAME" && scp -q -i "$KEY" "$TMP" "$HOST:$REMOTE_DIR/data/$NAME/config.json"; rm -f "$TMP"
"${SSH[@]}" "tmux new-session -d -s $NAME 'cd ~/$REMOTE_DIR && nice -n 19 ionice -c3 engine/build/spicesim batch data/$NAME/config.json data/$NAME > data/$NAME/run.log 2>&1'"
echo "started $NAME on $T of $N CPUs (nice 19); progress: bash deploy/aws/status.sh $NAME ; results: bash deploy/aws/pull.sh $NAME"
