#!/bin/sh
set -eu
cd "$(dirname "$0")"
.venv/bin/python -m ruff check adv_detection tests desktop
.venv/bin/python -m ruff format --check adv_detection tests desktop
.venv/bin/python -m pytest -q
.venv/bin/python -m adv_detection.collection rules
npm --prefix frontend test
npm --prefix frontend run build
.venv/bin/python - <<'PY'
import json
import os
import tomllib
import plistlib
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from adv_detection.api import create_app

version = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
for name in ("package.json", "package-lock.json"):
    assert json.loads((Path("frontend") / name).read_text())["version"] == version
assert plistlib.loads(Path("desktop/Info.plist").read_bytes())["CFBundleShortVersionString"] == version
for path, marker in [("desktop/package.sh","--version "),("desktop/windows.iss","AppVersion="),("desktop/portable_build.py","Version: ")]:
    assert marker+version in Path(path).read_text()
if os.getenv("GITHUB_REF_TYPE") == "tag":
    assert os.environ["GITHUB_REF_NAME"] == "v" + version
with TemporaryDirectory() as root:
    app = create_app(root=Path(root))
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        assert client.get("/").status_code == 200
        assert client.get("/api/runs").json() == []
        assert client.get("/api/status").json()["active"] is None
print(f"v{version} application smoke check passed")
PY
