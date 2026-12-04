#!/usr/bin/env bash
# Start a batch in tmux on the instance (survives ssh drops; resumable shards).
#   bash deploy/aws/run.sh CONFIG.json NAME     -> remote ~/spicerush/data/NAME
. "$(dirname "$0")/common.sh"
CFG="$1"; NAME="$2"
"${SSH[@]}" "mkdir -p ~/$REMOTE_DIR/data/$NAME" && scp -i "$KEY" "$CFG" "$HOST:$REMOTE_DIR/data/$NAME/config.json"
"${SSH[@]}" "tmux new-session -d -s $NAME 'cd ~/$REMOTE_DIR && nice -n 5 engine/build/spicesim batch data/$NAME/config.json data/$NAME > data/$NAME/run.log 2>&1'"
echo "started $NAME; progress: bash deploy/aws/pull.sh $NAME (manifest.json lists finished shards)"
