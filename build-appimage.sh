#!/usr/bin/env bash
# Build a self-contained x86_64 AppImage for Rclip Control Centre.
# Run this on a Linux x86_64 machine with internet access.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if [[ "$(uname -m)" != "x86_64" ]]; then
    echo "ERROR: This build script currently targets x86_64 Linux; detected: $(uname -m)" >&2
    exit 2
fi

PYTHON="${PYTHON:-python3}"
if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "ERROR: $PYTHON was not found." >&2
    exit 2
fi

if [[ ! -d .venv ]]; then
    "$PYTHON" -m venv .venv
fi
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install . appimage

python -m appimage.ctl check
python -m appimage.ctl build

APPIMAGE="$(find dist -maxdepth 1 -type f -name '*x86_64.AppImage' -print -quit)"
if [[ -z "$APPIMAGE" ]]; then
    echo "ERROR: Build finished but no x86_64 AppImage was found in dist/." >&2
    exit 1
fi
chmod +x "$APPIMAGE"
echo
echo "AppImage created: $ROOT/$APPIMAGE"
echo "Test it with: $APPIMAGE"
