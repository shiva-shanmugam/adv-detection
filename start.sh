#!/bin/sh
set -eu
cd "$(dirname "$0")"
PYTHON="${PYTHON:-.venv/bin/python}"
if [ ! -x "$PYTHON" ]; then
  echo "Set up the project virtual environment first (see README.md)." >&2
  exit 1
fi
if [ ! -d frontend/node_modules ]; then
  echo "Install the frontend dependencies with npm --prefix frontend ci first." >&2
  exit 1
fi
npm --prefix frontend run build
exec "$PYTHON" -m adv_detection.api
