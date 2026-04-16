#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

NATS_MONITOR_URL="http://localhost:8222/varz"
NATS_PID=""
NATS_STARTED_BY_SCRIPT=0

log() {
  echo "[start-all] $*"
}

check_nats_health() {
  curl -fsS "${NATS_MONITOR_URL}" >/dev/null 2>&1
}

wait_for_nats() {
  local attempts="${1:-15}"
  local delay_seconds="${2:-1}"
  local i

  for ((i=1; i<=attempts; i++)); do
    if check_nats_health; then
      log "NATS health check passed (${NATS_MONITOR_URL})."
      return 0
    fi
    log "Waiting for NATS to become healthy (attempt ${i}/${attempts})..."
    sleep "${delay_seconds}"
  done

  return 1
}

ensure_nats() {
  if check_nats_health; then
    log "Detected healthy NATS instance already running."
    return 0
  fi

  if ! command -v nats-server >/dev/null 2>&1; then
    log "ERROR: 'nats-server' binary not found in PATH. Install NATS server first."
    return 1
  fi

  log "Starting native NATS server (JetStream enabled)."
  nats-server -js -p 4222 -m 8222 &
  NATS_PID=$!
  NATS_STARTED_BY_SCRIPT=1

  if ! wait_for_nats 20 1; then
    log "ERROR: NATS failed health check at ${NATS_MONITOR_URL}."
    return 1
  fi

  return 0
}

ensure_nats

./scripts/start-backend.sh &
BACKEND_PID=$!

./scripts/start-kernel.sh &
KERNEL_PID=$!

cleanup() {
  kill "${BACKEND_PID}" "${KERNEL_PID}" 2>/dev/null || true

  if [[ "${NATS_STARTED_BY_SCRIPT}" -eq 1 ]] && [[ -n "${NATS_PID}" ]]; then
    log "Stopping NATS (pid=${NATS_PID}) started by this script."
    kill "${NATS_PID}" 2>/dev/null || true
  fi
}
trap cleanup EXIT

wait
