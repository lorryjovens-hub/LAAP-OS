#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STATE_DIR="${LAAPD_LITE_STATE_DIR:-$HOME/.local/state/laapd-lite}"
SOCKET="${LAAPD_LITE_SOCKET:-/tmp/laapd-lite.sock}"
TCP="${LAAPD_LITE_TCP:-127.0.0.1:47820}"
mkdir -p "$STATE_DIR"

cd "$ROOT/prototype"
exec env PYTHONPATH="$ROOT/prototype" python3 -m laapd_lite serve \
  --socket "$SOCKET" \
  --tcp "$TCP" \
  --audit "$STATE_DIR/audit.jsonl" \
  --consent "$STATE_DIR/consent.json" \
  "$@"
