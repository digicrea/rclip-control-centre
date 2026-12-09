#!/usr/bin/env bash
# Start Rclip Control Centre from this folder (uses the system Python and the APT-installed PySide6).
cd "$(dirname "$(readlink -f "$0")")" || exit 1
exec python3 -m rclip_control "$@"
