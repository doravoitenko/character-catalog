#!/usr/bin/env bash
# Builds the macOS release files of Character Catalog:
#   dist/Character Catalog.app                              the window application
#   dist/catalog-cli                                        the console tool (one executable)
#   dist/CharacterCatalog-<version>-mac-<arch>.dmg / .zip   installer image and archive
#   dist/catalog-cli-<version>-mac-<arch>.zip               console tool archive
#   dist/SHA256SUMS.txt                                     checksums of the three files above
#
# Usage, from anywhere:   ./packaging/build_mac.sh
# Needs: a Mac, Python 3.9+ and
#   python3 -m pip install -r requirements.txt -r requirements-build.txt
set -euo pipefail

cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-python3}"
APP_NAME="$("$PYTHON" -c 'import app_info; print(app_info.APP_NAME)')"
VERSION="$("$PYTHON" -c 'import app_info; print(app_info.VERSION)')"
ARCH="$(uname -m)"
TAG="$VERSION-mac-$ARCH"
APP_BUNDLE="dist/$APP_NAME.app"

step() { printf '\n==> %s\n' "$1"; }
fail() { printf '\nERROR: %s\n' "$1" >&2; exit 1; }

[ "$(uname -s)" = "Darwin" ] || fail "This script builds the macOS version and must run on a Mac."
"$PYTHON" -m PyInstaller --version >/dev/null 2>&1 \
    || fail "PyInstaller is missing. Run: $PYTHON -m pip install -r requirements-build.txt"

step "1/7 Running the tests"
"$PYTHON" -m pytest -q

step "2/7 Cleaning previous builds"
rm -rf build dist staging ./*.spec

step "3/7 Building the window application"
"$PYTHON" -m PyInstaller --noconfirm --clean --windowed \
    --name "$APP_NAME" \
    --osx-bundle-identifier edu.optima.charactercatalog \
    --exclude-module tkinter \
    gui_app.py

step "4/7 Building the console tool"
"$PYTHON" -m PyInstaller --noconfirm --onefile --console \
    --name catalog-cli \
    --exclude-module tkinter \
    catalog_app.py

step "5/7 Smoke test of the console tool"
SMOKE_HOME="$(mktemp -d)"
trap 'rm -rf "$SMOKE_HOME"' EXIT
OUTPUT="$(printf 'list\nexit\n' | CHARACTER_CATALOG_HOME="$SMOKE_HOME" ./dist/catalog-cli)" \
    || fail "catalog-cli exited with an error"
printf '%s\n' "$OUTPUT" | grep -q "Amber" || fail "catalog-cli did not list the starter characters"
[ -f "$SMOKE_HOME/catalog.json" ] || fail "catalog-cli did not create its data file in CHARACTER_CATALOG_HOME"
./dist/catalog-cli --version
echo "catalog-cli: OK"

step "6/7 Starting the application window for a few seconds (a window will appear)"
GUI_BIN="$APP_BUNDLE/Contents/MacOS/$APP_NAME"
[ -x "$GUI_BIN" ] || fail "The application bundle is incomplete: $GUI_BIN not found"
CHARACTER_CATALOG_HOME="$SMOKE_HOME" "$GUI_BIN" &
GUI_PID=$!
sleep 6
if kill -0 "$GUI_PID" 2>/dev/null; then
    kill "$GUI_PID"
    wait "$GUI_PID" 2>/dev/null || true
    echo "Application window: OK (it started and kept running)"
else
    fail "The window exited right after the start. Run it from Terminal to see the error: \"$GUI_BIN\""
fi

step "7/7 Creating the DMG, the archives and the checksums"
mkdir staging
ditto "$APP_BUNDLE" "staging/$APP_NAME.app"
ln -s /Applications staging/Applications
cp -R samples staging/samples
cp packaging/INSTALL.txt staging/INSTALL.txt
hdiutil create -volname "$APP_NAME" -srcfolder staging -ov -format UDZO "dist/CharacterCatalog-$TAG.dmg"
ditto -c -k --keepParent "$APP_BUNDLE" "dist/CharacterCatalog-$TAG.zip"
ditto -c -k --keepParent dist/catalog-cli "dist/catalog-cli-$TAG.zip"
( cd dist && shasum -a 256 "CharacterCatalog-$TAG.dmg" "CharacterCatalog-$TAG.zip" "catalog-cli-$TAG.zip" > SHA256SUMS.txt )
rm -rf staging ./*.spec

printf '\nDone. Release files:\n'
ls -lh dist/*.dmg dist/*.zip dist/SHA256SUMS.txt
