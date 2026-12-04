#!/usr/bin/env bash
# Shared by push/run/pull. deploy/aws/server.env (git-ignored) must define HOST=user@ip and KEY=/path/key.pem
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(cd "$HERE/../.." && pwd)"
[ -f "$HERE/server.env" ] || { echo "missing deploy/aws/server.env (HOST=user@ip, KEY=/path/key.pem)" >&2; exit 2; }
# shellcheck disable=SC1091
. "$HERE/server.env"
REMOTE_DIR="${REMOTE_DIR:-spicerush}"
SSH=(ssh -i "$KEY" -o StrictHostKeyChecking=accept-new "$HOST")
