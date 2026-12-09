"""Discover image-capable Linux desktop applications and launch them safely.

This module uses only the Python standard library and follows the XDG
application directory conventions. It does not invoke a shell.
"""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
from urllib.parse import quote


@dataclass(frozen=True)
class DesktopApplication:
    desktop_id: str
    name: str
    exec_line: str
    icon: str
    desktop_file: Path
    terminal: bool = False


def application_dirs(environ: dict[str, str] | None = None) -> list[Path]:
    env = os.environ if environ is None else environ
    data_home = Path(env.get("XDG_DATA_HOME", str(Path.home() / ".local/share")))
    data_dirs = [Path(p) for p in env.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":") if p]
    result: list[Path] = []
    for base in [data_home, *data_dirs]:
        appdir = base / "applications"
        if appdir not in result:
            result.append(appdir)
    return result


def _desktop_entry(path: Path) -> dict[str, str]:
    """Read the [Desktop Entry] group without evaluating any desktop-file code."""
    values: dict[str, str] = {}
    in_group = False
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return values
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            if in_group:
                break
            in_group = line == "[Desktop Entry]"
            continue
        if in_group and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def _truth(value: str) -> bool:
    return value.strip().lower() == "true"


def _try_exec_ok(value: str) -> bool:
    if not value:
        return True
    try:
        candidate = shlex.split(value, posix=True)[0]
    except (ValueError, IndexError):
        return False
    if os.path.isabs(candidate):
        return os.path.isfile(candidate) and os.access(candidate, os.X_OK)
    return shutil.which(candidate) is not None


def _exec_command_exists(exec_line: str) -> bool:
    try:
        command = shlex.split(exec_line, posix=True)[0]
    except (ValueError, IndexError):
        return False
    if os.path.isabs(command):
        return os.path.isfile(command) and os.access(command, os.X_OK)
    return shutil.which(command) is not None


def discover_image_viewers(
    *,
    directories: Iterable[Path] | None = None,
    environ: dict[str, str] | None = None,
) -> list[DesktopApplication]:
    """Return visible installed desktop apps advertising image MIME support.

    Higher-priority XDG application directories override lower-priority entries
    with the same desktop ID, including Hidden=true tombstones.
    """
    dirs = list(directories) if directories is not None else application_dirs(environ)
    seen: set[str] = set()
    found: list[DesktopApplication] = []
    desktop = (environ or os.environ).get("XDG_CURRENT_DESKTOP", "KDE").upper().split(":")
    for appdir in dirs:
        if not appdir.is_dir():
            continue
        try:
            files = sorted(appdir.rglob("*.desktop"), key=lambda p: str(p).lower())
        except OSError:
            continue
        for path in files:
            try:
                rel = path.relative_to(appdir).as_posix()
            except ValueError:
                continue
            desktop_id = rel.replace("/", "-")
            if desktop_id in seen:
                continue
            seen.add(desktop_id)
            entry = _desktop_entry(path)
            if not entry or entry.get("Type", "Application") != "Application":
                continue
            if _truth(entry.get("Hidden", "false")) or _truth(entry.get("NoDisplay", "false")):
                continue
            only_show = [x.upper() for x in entry.get("OnlyShowIn", "").split(";") if x]
            not_show = [x.upper() for x in entry.get("NotShowIn", "").split(";") if x]
            if only_show and not any(x in desktop for x in only_show):
                continue
            if any(x in desktop for x in not_show):
                continue
            if _truth(entry.get("Terminal", "false")):
                continue
            exec_line = entry.get("Exec", "")
            name = entry.get("Name", "").strip()
            if not exec_line or not name or not _try_exec_ok(entry.get("TryExec", "")):
                continue
            if not _exec_command_exists(exec_line):
                continue
            mime_types = [x.lower() for x in entry.get("MimeType", "").split(";") if x]
            categories = [x.lower() for x in entry.get("Categories", "").split(";") if x]
            image_capable = any(m.startswith("image/") for m in mime_types) or any(
                c in {"graphics", "viewer", "photography"} for c in categories
            )
            if not image_capable:
                continue
            found.append(DesktopApplication(
                desktop_id=desktop_id,
                name=name,
                exec_line=exec_line,
                icon=entry.get("Icon", ""),
                desktop_file=path,
                terminal=False,
            ))
    found.sort(key=lambda app: (app.name.casefold(), app.desktop_id.casefold()))
    return found


def build_launch_args(app: DesktopApplication, files: Iterable[str | Path]) -> tuple[str, list[str]]:
    """Expand Desktop Entry Exec field codes for local files, without a shell."""
    paths = [str(Path(p).expanduser().resolve()) for p in files]
    if not paths:
        raise ValueError("No image files were supplied.")
    tokens = shlex.split(app.exec_line, posix=True)
    if not tokens:
        raise ValueError(f"{app.name} has an empty launch command.")
    if len(paths) > 1 and any(token in ("%f", "%u") for token in tokens):
        raise ValueError(
            f"{app.name} only declares support for one file per launch. "
            "Select one image or choose a viewer whose desktop entry supports multiple files."
        )

    expanded: list[str] = []
    consumed_files = False
    for token in tokens:
        if token in ("%F", "%U"):
            expanded.extend(paths if token == "%F" else ["file://" + quote(p) for p in paths])
            consumed_files = True
            continue
        if token in ("%f", "%u"):
            p = paths[0]
            expanded.append(p if token == "%f" else "file://" + quote(p))
            consumed_files = True
            continue
        if token == "%i":
            if app.icon:
                expanded.extend(["--icon", app.icon])
            continue
        if token == "%c":
            expanded.append(app.name)
            continue
        if token == "%k":
            expanded.append(str(app.desktop_file))
            continue
        if token in ("%d", "%D", "%n", "%N", "%v", "%m"):
            continue

        # Embedded field codes are uncommon but legal in some desktop files.
        value = token.replace("%%", "\0PERCENT\0")
        value = value.replace("%c", app.name).replace("%k", str(app.desktop_file))
        value = value.replace("%f", paths[0]).replace("%u", "file://" + quote(paths[0]))
        value = value.replace("\0PERCENT\0", "%")
        # Unknown/unsupported field codes must not leak into argv.
        if "%" in value:
            import re
            value = re.sub(r"%[fFuUickdDnNvm]", "", value)
        expanded.append(value)

    if not consumed_files:
        expanded.extend(paths)
    if not expanded:
        raise ValueError(f"Could not construct a launch command for {app.name}.")
    return expanded[0], expanded[1:]


def launch_in_viewer(app: DesktopApplication, files: Iterable[str | Path]) -> None:
    """Launch the selected desktop app with one or more local image paths."""
    program, args = build_launch_args(app, files)
    subprocess.Popen(
        [program, *args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )
