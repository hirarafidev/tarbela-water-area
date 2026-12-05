#!/usr/bin/env bash
# Step 02: install Python and this project's packages into a virtual environment (run once).
set -euo pipefail
cd "$(dirname "$0")"

VENV="$HOME/.venvs/$(basename "$PWD")"

sudo apt-get update
sudo apt-get install -y python3-venv python3-pip

python3 -m venv "$VENV"
"$VENV/bin/python" -m pip install --upgrade pip wheel
"$VENV/bin/python" -m pip install -r requirements.txt
"$VENV/bin/python" src/pipeline.py check

echo "Environment ready at $VENV"
