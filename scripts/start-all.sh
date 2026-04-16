#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

NATS_MONITOR_URL="http://localhost:8222/varz"
BACKEND_HEALTH_URL="http://localhost:8765/health"
NATS_PID=""
BACKEND_PID=""
KERNEL_PID=""
NATS_STARTED_BY_SCRIPT=0

log() {
  echo "[start-all] $*"
}

check_url_health() {
  local url="$1"
  curl -fsS "$url" >/dev/null 2>&1
}

wait_for_url() {
  local url="$1"
  local label="$2"
  local attempts="${3:-20}"
  local delay_seconds="${4:-1}"
  local i

  for ((i=1; i<=attempts; i++)); do
    if check_url_health "$url"; then
      log "$label is healthy ($url)."
      return 0
    fi
    log "Waiting for $label health (attempt ${i}/${attempts})..."
    sleep "$delay_seconds"
  done

  return 1
}

ensure_nats() {
  log "[1/4] Ensuring NATS is running"

  if check_url_health "$NATS_MONITOR_URL"; then
    log "NATS already healthy."
    return 0
  fi

  if ! command -v nats-server >/dev/null 2>&1; then
    log "ERROR: 'nats-server' binary not found in PATH. Install NATS server first."
    return 1
  fi

  nats-server -js -p 4222 -m 8222 &
  NATS_PID=$!
  NATS_STARTED_BY_SCRIPT=1

  if ! wait_for_url "$NATS_MONITOR_URL" "NATS" 20 1; then
    log "ERROR: NATS failed health check at ${NATS_MONITOR_URL}."
    return 1
  fi
}

start_backend() {
  log "[2/4] Starting sovereign memory backend"

  python3 -m pip install -r backend/requirements.txt
  python3 backend/pythonserver.py &
  BACKEND_PID=$!

  if ! wait_for_url "$BACKEND_HEALTH_URL" "Backend" 20 1; then
    log "ERROR: Backend failed health check at ${BACKEND_HEALTH_URL}."
    return 1
  fi
}

build_kernel() {
  log "[3/4] Building TypeScript kernel"

  if command -v bun >/dev/null 2>&1; then
    bun install
    bun run build
  else
    npm install
    npm run build
  fi
}

start_kernel() {
  log "[4/4] Starting kernel (mode: ${1:-agent})"
  ./scripts/start-kernel.sh "$@" &
  KERNEL_PID=$!
}

cleanup() {
  kill "${KERNEL_PID:-}" "${BACKEND_PID:-}" 2>/dev/null || true

  if [[ "${NATS_STARTED_BY_SCRIPT}" -eq 1 ]] && [[ -n "${NATS_PID}" ]]; then
    log "Stopping NATS (pid=${NATS_PID}) started by this script."
    kill "${NATS_PID}" 2>/dev/null || true
  fi
}
trap cleanup EXIT

ensure_nats
start_backend
build_kernel
start_kernel "$@"

wait
