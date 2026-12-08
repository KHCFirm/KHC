#!/usr/bin/env bash
# Run from any directory. This script never changes Git history or remotes.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
exec .venv/bin/python -m streamlit run provider_finder.py
