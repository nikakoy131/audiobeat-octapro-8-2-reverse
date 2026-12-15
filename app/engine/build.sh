#!/usr/bin/env bash
# build.sh — freeze the engine with PyInstaller (host build). ONEFILE=1 builds the one-file
# comparison variant into dist-onefile/. Output: app/engine/dist/octapro-engine/octapro-engine.
set -euo pipefail
cd "$(dirname "$0")/../.."
uv sync --quiet --group freeze --extra ble
if [ "${ONEFILE:-0}" = 1 ]; then
  uv run pyinstaller --noconfirm --clean app/engine/octapro-engine.spec \
    --distpath app/engine/dist-onefile --workpath app/engine/build-onefile
else
  uv run pyinstaller --noconfirm --clean app/engine/octapro-engine.spec \
    --distpath app/engine/dist --workpath app/engine/build
fi
git checkout -- src/octapro/_version.py 2>/dev/null || true
