#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m pip install -r backend/requirements.txt
python3 backend/pythonserver.py
