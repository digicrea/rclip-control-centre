#!/usr/bin/env bash
set -euo pipefail

TEMPLATE_DIR="$APPDIR/python/lib/python3.14/site-packages/PySide6/scripts/deploy_lib"

if [[ -d "$TEMPLATE_DIR" ]]; then
    find "$TEMPLATE_DIR" -type f -name '*.tmpl.py' -delete
fi
