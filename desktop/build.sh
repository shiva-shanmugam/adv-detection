#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
[ "$(uname -sm)" = "Darwin arm64" ] || { echo "Requires Apple Silicon macOS"; exit 1; }
./verify.sh
./desktop/freeze.sh
./desktop/package.sh
