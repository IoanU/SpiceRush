#!/usr/bin/env bash
# Run the current champion (workflow/champion.json: params on top of the checked-out code) against
# a server. For the competition: check out the champion's ref first (git switch main && git pull).
#   bash scripts/run-champion.sh --server https://PROD --api-key KEY [--display-name NAME] [...]
# champion.json "runtime": "py" (default, spicebot) or "cpp" (engine/build/spicebot_cpp; build it first:
#   cmake -S engine -B engine/build && cmake --build engine/build -j 8 --target spicebot_cpp).
set -euo pipefail
source "$(dirname "$0")/env.sh"
# CHAMPION_FILE relative to where the command is run (resolved before the cd below)
if [ -n "${CHAMPION_FILE:-}" ]; then CHAMPION_FILE="$(cd "$(dirname "$CHAMPION_FILE")" && pwd)/$(basename "$CHAMPION_FILE")"; fi
cd "$SPICERUSH_ROOT/bots"
# CHAMPION_FILE: another champion file (e.g. one written by bots/learn/between_rounds.py); default = the real one
CHAMPION_FILE="${CHAMPION_FILE:-$SPICERUSH_ROOT/workflow/champion.json}"
read -r RUNTIME STRATEGY PARAMS < <(uv run python -c "import json,sys;c=json.load(open(sys.argv[1]));print(c.get('runtime','py'), c['strategy'], json.dumps(c['params'],separators=(',',':')))" "$CHAMPION_FILE")
echo "[run-champion] $CHAMPION_FILE: $RUNTIME $STRATEGY" >&2
mkdir -p ../runs/live
# https:// server + C++ bot (no OpenSSL in the build): start the local TLS tunnel and point the bot at it,
# with the real host in the Host header. TUNNEL_PORT (default 18443), TUNNEL_ARGS (e.g. --cafile X).
if [ "$RUNTIME" = "cpp" ]; then
  ARGS=("$@"); for i in "${!ARGS[@]}"; do
    if [ "${ARGS[$i]}" = "--server" ] && [[ "${ARGS[$((i + 1))]:-}" == https://* ]]; then
      URL="${ARGS[$((i + 1))]}"; HOSTPART="${URL#https://}"; HOSTPART="${HOSTPART%%/*}"
      PORT_T="${TUNNEL_PORT:-18443}"
      uv run python ../scripts/tls_tunnel.py "$URL" --port "$PORT_T" ${TUNNEL_ARGS:-} &
      TUNNEL_PID=$!; trap 'kill $TUNNEL_PID 2>/dev/null' EXIT; sleep 2
      ARGS[$((i + 1))]="http://127.0.0.1:$PORT_T"; ARGS+=(--host-header "$HOSTPART")
      echo "[run-champion] https -> TLS tunnel 127.0.0.1:$PORT_T (Host: $HOSTPART)" >&2
    fi
  done
  set -- "${ARGS[@]}"
fi
# Supervisor (RESTART=0 to disable): restart after any abnormal exit (crash, network loss at start) —
# the bot resyncs phase/contracts/prices on start. Clean finish (exit 0) or a bad key/usage (2, 64) stops it.
run_bot() {
  if [ "$RUNTIME" = "cpp" ]; then
    BIN="$SPICERUSH_ROOT/engine/build/spicebot_cpp"
    [ -x "$BIN" ] || BIN="$BIN.exe"
    [ -x "$BIN" ] || { echo "spicebot_cpp not built: cmake --build engine/build --target spicebot_cpp" >&2; return 64; }
    "$BIN" --policy "$STRATEGY" --params "$PARAMS" --log-dir ../runs/live "$@"
  else
    uv run python -m spicebot --strategy "$STRATEGY" --params "$PARAMS" --log-dir ../runs/live "$@"
  fi
}
n=0
while true; do
  set +e; run_bot "$@"; code=$?; set -e
  if [ "${RESTART:-1}" = "0" ] || [ "$code" = 0 ] || [ "$code" = 2 ] || [ "$code" = 64 ]; then exit "$code"; fi
  n=$((n + 1))
  if [ "$n" -gt 50 ]; then echo "[run-champion] gave up after $n restarts" >&2; exit "$code"; fi
  echo "[run-champion] $(date +%H:%M:%S) bot exited with code $code -> restart #$n in 2 s" >&2
  sleep 2
done
