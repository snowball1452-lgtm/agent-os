#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

./scripts/start-backend.sh &
BACKEND_PID=$!

./scripts/start-kernel.sh &
KERNEL_PID=$!

cleanup() {
  kill ${BACKEND_PID} ${KERNEL_PID} 2>/dev/null || true
}
trap cleanup EXIT

wait
