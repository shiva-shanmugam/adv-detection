#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
[ "$(uname -sm)" = "Darwin arm64" ] || { echo "Requires Apple Silicon macOS"; exit 1; }
mkdir -p dist .venv/desktop
work=$(mktemp -d "$PWD/.venv/desktop/app.XXXXXX")
app="$work/Adv Detection.app"
target="$app/Contents"
mkdir -p "$target/MacOS" "$target/Resources"
cp desktop/Info.plist "$target/"
plutil -lint "$target/Info.plist"
swiftc -swift-version 6 -module-cache-path .venv/desktop/swift -target arm64-apple-macos15.0 \
  desktop/main.swift -o "$target/MacOS/AdvDetection"
ditto .venv/desktop/out/forge-service "$target/Resources/forge-service"
if find "$target" \( -iname '*.gguf' -o -name runs -o -name library.json -o -name report.json \) | grep -q .; then
    echo 'Unexpected local data in service'
    exit 1
fi
if [ -n "${ADV_MAC_APP_IDENTITY:-}" ]; then
    codesign --force --deep --options runtime --sign "$ADV_MAC_APP_IDENTITY" "$app"
else
    codesign --force --sign - "$app"
fi
codesign --verify --strict "$app"
"$target/Resources/forge-service/forge-service" --check
set --
if [ -n "${ADV_MAC_INSTALLER_IDENTITY:-}" ]; then
    set -- --sign "$ADV_MAC_INSTALLER_IDENTITY"
fi
pkgbuild "$@" --component "$app" --install-location /Applications \
    --identifier io.github.shiva-shanmugam.adv-detection --version 3.0.0 "$work/Adv-Detection-arm64.pkg"
if [ -n "${ADV_MAC_INSTALLER_IDENTITY:-}" ]; then
    pkgutil --check-signature "$work/Adv-Detection-arm64.pkg"
fi
pkgutil --payload-files "$work/Adv-Detection-arm64.pkg" > "$work/files.txt"
grep -q 'Contents/MacOS/AdvDetection$' "$work/files.txt"
grep -q 'Contents/Resources/forge-service/forge-service$' "$work/files.txt"
# Replace our previous build without merging stale resources into the signed bundle.
if [ -e "dist/Adv Detection.app" ]; then
    mv "dist/Adv Detection.app" "$work/previous.app"
fi
ditto "$app" "dist/Adv Detection.app"
codesign --verify --strict "dist/Adv Detection.app"
cp "$work/Adv-Detection-arm64.pkg" dist/
(cd dist && shasum -a 256 Adv-Detection-arm64.pkg > SHA256SUMS)
echo 'Built dist/Adv-Detection-arm64.pkg'
