#!/usr/bin/env bash
# Build the whole environment: a Python 3.12 venv in .venv with pinned packages,
# Maia-3 weights, and the pinned engines, tools and book in engines/.
# Safe to re-run; finished steps are skipped.
#
#   scripts/setup.sh            # build only
#   scripts/setup.sh --smoke    # build, then play the 10-game smoke match
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v uv >/dev/null 2>&1; then
  echo "uv is required: https://docs.astral.sh/uv/ (brew install uv)" >&2
  exit 1
fi

[ -x .venv/bin/python ] || uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -q -r requirements.lock
uv pip install --python .venv/bin/python -q --no-deps -e .

.venv/bin/python scripts/fetch_engines.py
MODEL=$(.venv/bin/python -c "import tomllib;print(tomllib.load(open('config/engines.toml','rb'))['maia3']['model'])")
.venv/bin/maia3-cache --model "$MODEL" >/dev/null
echo "environment ready: activate with 'source .venv/bin/activate'"

if [ "${1:-}" = "--smoke" ]; then
  .venv/bin/python -m hce.smoke
fi
