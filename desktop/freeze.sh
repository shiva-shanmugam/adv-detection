#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p .venv/desktop
assets=$(mktemp -d "$PWD/.venv/desktop/assets.XXXXXX")
.venv/bin/python desktop/assets.py "$assets"
export PYINSTALLER_CONFIG_DIR="$PWD/.venv/desktop/cache"
.venv/bin/python -m PyInstaller --noconfirm --onedir --name forge-service \
  --distpath .venv/desktop/out --workpath .venv/desktop/work --specpath .venv/desktop \
  --paths "$PWD" --add-data "$PWD/frontend/dist:frontend/dist" \
  --add-data "$assets/examples:examples" --add-data "$assets/rules:rules" --add-data "$assets/notices:notices" \
  --collect-all llama_cpp --copy-metadata pysigma --copy-metadata pysigma-backend-sqlite \
  --hidden-import multipart --hidden-import python_multipart --hidden-import evtx \
  --exclude-module pytest --exclude-module tkinter --exclude-module matplotlib \
  desktop/service.py
.venv/desktop/out/forge-service/forge-service --check
