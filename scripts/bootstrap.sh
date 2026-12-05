#!/usr/bin/env bash
# Create the project virtualenv from the lockfile. Needs Python 3.12 and network access to PyPI.
# Usage: scripts/bootstrap.sh   (run from the repository root or any worktree root)
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3.12}"
"$PY" -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet --require-hashes -r requirements.lock
.venv/bin/python -m pip install --quiet --no-deps -e .
.venv/bin/python -c "import pydantic, sys; print('python', sys.version.split()[0], 'pydantic', pydantic.VERSION)"
