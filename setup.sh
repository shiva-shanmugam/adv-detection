#!/bin/sh
# Install from a checkout or unpacked source release, never into system Python.
set -eu
cd "$(dirname "$0")"
case "${1:-}" in
    "") extras='.[dev,llm]' ;;
    --no-llm) extras='.[dev]' ;;
    *) echo 'usage: ./setup.sh [--no-llm]' >&2; exit 2 ;;
esac
command -v npm >/dev/null || { echo 'Install Node.js 22.12+ with npm.' >&2; exit 1; }
node -e 'const [a,b] = process.versions.node.split(".").map(Number); if (a<22 || (a===22 && b<12)) { console.error("Node.js 22.12+ required"); process.exit(1) }'
if [ ! -x .venv/bin/python ]; then
    interpreter="${PYTHON:-python3.12}"
    command -v "$interpreter" >/dev/null || interpreter=python3
    "$interpreter" -c 'import sys; assert (3,12) <= sys.version_info < (3,15), "Set PYTHON to a Python 3.12-3.14 interpreter."'
    "$interpreter" -m venv .venv
fi
.venv/bin/python -m pip install --disable-pip-version-check -e "$extras"
.venv/bin/python -m pip check
npm --prefix frontend ci --no-audit --no-fund
echo 'Setup complete. Run ./start.sh to open the local service.'
