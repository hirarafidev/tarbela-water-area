#!/usr/bin/env bash
# Step 03: find Sentinel-2 scenes over the reservoir and rank the clearest dates in each month.
set -euo pipefail
cd "$(dirname "$0")"
VENV="$HOME/.venvs/$(basename "$PWD")"
[ -f "$VENV/bin/activate" ] || { echo "Run 02-ubuntu-install-python-env.sh first."; exit 1; }
source "$VENV/bin/activate"
python src/pipeline.py search
