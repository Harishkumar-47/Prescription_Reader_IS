#!/usr/bin/env bash
# One-command setup for the free, high-accuracy reader on a fresh machine.
# Needs Python 3 and a FREE Google AI Studio key (no card):
#   https://aistudio.google.com/apikey
# Run:  ./setup.sh
set -euo pipefail
cd "$(dirname "$0")"

echo "Creating a local Python environment…"
python3 -m venv .venv
./.venv/bin/pip install -q --upgrade pip
# Vision mode needs no GPU and no torch, just these:
./.venv/bin/pip install -q Pillow rapidfuzz numpy

if [ ! -f data/india_medicines.csv ]; then
  echo "Downloading the ~250k-name medicine catalog (one time)…"
  ./.venv/bin/python scripts/expand_catalog.py
fi

if [ ! -f .env ]; then
  echo
  echo "Paste your FREE Gemini API key from https://aistudio.google.com/apikey"
  read -rsp "Key (input hidden): " KEY; echo
  if [ -z "${KEY:-}" ]; then echo "No key entered. Re-run ./setup.sh"; exit 1; fi
  { echo "GEMINI_API_KEY=$KEY"
    echo "PRESCRIPTION_VISION_PROVIDER=gemini"
    echo "PRESCRIPTION_VISION_MODEL=gemini-3.5-flash-lite"
    echo "PRESCRIPTION_VISION_OCR=1"; } > .env
  chmod 600 .env
  echo "Saved key to .env (kept private, never committed)."
fi

echo
echo "Starting the reader at http://127.0.0.1:8000  (Ctrl+C to stop)"
set -a; . ./.env; set +a
exec ./.venv/bin/python app.py --vision
