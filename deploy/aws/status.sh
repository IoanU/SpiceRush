#!/usr/bin/env bash
# Health of the shared instance + progress of a batch. Usage: bash deploy/aws/status.sh [NAME]
# Shows load, memory, the paper-trading services (must stay "active") and finished shards.
. "$(dirname "$0")/common.sh"
NAME="${1:-}"
"${SSH[@]}" "uptime; free -m | head -2; systemctl list-units --type=service --no-pager --no-legend 'paper*' 'watchdog*' 'live*' 2>/dev/null | awk '{print \$1, \$3, \$4}'; tmux ls 2>/dev/null; if [ -n '$NAME' ]; then ls ~/$REMOTE_DIR/data/$NAME | grep -c shard | xargs echo 'shard files:'; tail -2 ~/$REMOTE_DIR/data/$NAME/run.log; fi"
