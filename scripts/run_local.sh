#!/usr/bin/env bash
# Run one experiment locally: starts Ray and the server, runs N clients, then stops the server.
# usage: scripts/run_local.sh <experiment_folder> [num_clients]
set -euo pipefail

exp="${1:?usage: scripts/run_local.sh <experiment_folder> [num_clients]}"
clients="${2:-1}"
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python_bin="${PYTHON:-python3}"
cd "$repo"

rm -f "$exp"/ray_config.temp "$exp"/ray_namespace.temp "$exp"/ray_ready.temp
"$python_bin" run_server.py --config "$exp" &
server_pid=$!
cleanup() {
  kill -TERM "$server_pid" 2>/dev/null || true
  wait "$server_pid" 2>/dev/null || true
}
trap cleanup EXIT

for _ in $(seq 1 360); do
  [ -f "$exp/ray_ready.temp" ] && break
  kill -0 "$server_pid" 2>/dev/null || { echo "server exited before it was ready" >&2; exit 1; }
  sleep 0.5
done
[ -f "$exp/ray_ready.temp" ] || { echo "server not ready after 180 seconds" >&2; exit 1; }

pids=()
for i in $(seq 1 "$clients"); do
  if [ "$clients" -eq 1 ]; then
    "$python_bin" run_client.py --config "$exp" &
  else
    "$python_bin" run_client.py --config "$exp" --client-name "client_$i" &
  fi
  pids+=("$!")
done
status=0
for pid in "${pids[@]}"; do
  wait "$pid" || status=$?
done
exit "$status"
