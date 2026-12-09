"""Settings storage in ~/.config/rclip-control/config.json (no Qt, stdlib only)."""
from __future__ import annotations

import copy
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

APP_DIR_NAME = "rclip-control"

DEFAULTS: dict[str, Any] = {
    "rclip_dir": "",             # A: where the Rclip AppImage(s) live
    "selected_appimage": "",     # file name inside rclip_dir
    "collection_dir": "",        # B: the photo collection to search
    "output_mode": "list",       # "list" or "viewer"
    "viewer_desktop_id": "",     # selected XDG desktop application ID
    "top": 10,
    "no_indexing": False,
    "raw_support": False,
    "include_hidden": False,
    "extra_search_roots": [],    # folders the user added to the locator
    "declined_switch": "",       # newer AppImage the user said no to
}


def default_config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / APP_DIR_NAME


class Config:
    def __init__(self, directory: Path | str | None = None) -> None:
        self.dir = Path(directory) if directory else default_config_dir()
        self.path = self.dir / "config.json"
        self.data: dict[str, Any] = copy.deepcopy(DEFAULTS)
        self.load_warning: str | None = None

    def load(self) -> None:
        """Load settings. A damaged file is moved aside, never overwritten."""
        self.data = copy.deepcopy(DEFAULTS)
        self.load_warning = None
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("the top-level value is not an object")
        except (OSError, ValueError) as exc:
            backup = self.path.with_name(f"config.json.broken-{int(time.time())}")
            try:
                os.replace(self.path, backup)
                where = f"The damaged file was kept as {backup}."
            except OSError:
                where = "The damaged file could not be moved aside."
            self.load_warning = f"The settings file could not be read ({exc}). {where} Defaults are used."
            return
        for key, default in DEFAULTS.items():
            if key not in raw:
                continue
            value = raw[key]
            if isinstance(default, bool) != isinstance(value, bool):
                continue
            if isinstance(value, type(default)):
                self.data[key] = value
        for key, value in raw.items():          # keep unknown keys untouched
            if key not in DEFAULTS:
                self.data[key] = value

    def save(self) -> str | None:
        """Atomic write. Returns an error message, or None on success."""
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.dir, prefix=".config-", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(self.data, fh, indent=2, ensure_ascii=False)
                    fh.write("\n")
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp, self.path)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        except OSError as exc:
            return f"Settings could not be saved: {exc}"
        return None

    def __getitem__(self, key: str) -> Any:
        return self.data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.data[key] = value
