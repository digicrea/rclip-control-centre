"""Rclip discovery, version detection and capability parsing (no Qt).

Nothing here depends on a particular AppImage file name or version number.
"""
from __future__ import annotations

import errno
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .procutil import terminate_group

PROBE_TIMEOUT = 60  # the first start of an AppImage can be slow
VERSION_RE = re.compile(r"^\s*rclip\s+(\S+)\s*$", re.IGNORECASE | re.MULTILINE)
LONG_OPT_RE = re.compile(r"(?<![\w-])(--[A-Za-z][A-Za-z0-9-]*)")

FUSE_HINT = (
    "AppImages need FUSE 2 support on this system (package libfuse2t64 on recent Ubuntu/Kubuntu). "
    "This application never installs system packages by itself."
)


class ProbeError(Exception):
    pass


def is_appimage_name(name: str) -> bool:
    return name.lower().endswith(".appimage")


def looks_like_rclip(name: str) -> bool:
    return "rclip" in name.lower()


def parse_version_output(text: str) -> str | None:
    match = VERSION_RE.search(text or "")
    return match.group(1) if match else None


def version_key(version: str | None) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version or ""))


@dataclass(frozen=True)
class Capabilities:
    """Options an installed Rclip announces in its own --help text."""

    flags: frozenset[str]

    def has(self, flag: str) -> bool:
        return flag in self.flags

    def machine_format(self) -> str | None:
        """Most robust output format this version offers."""
        if self.has("--json"):
            return "json"
        if self.has("--null"):
            return "null"
        if self.has("--filepath-only"):
            return "filepath"
        return None


def parse_capabilities(help_text: str) -> Capabilities:
    return Capabilities(frozenset(LONG_OPT_RE.findall(help_text or "")))


@dataclass
class RclipInstall:
    path: Path
    version: str | None = None
    problem: str | None = None
    caps: Capabilities | None = None

    @property
    def valid(self) -> bool:
        return self.problem is None and self.version is not None

    @property
    def label(self) -> str:
        return f"Rclip {self.version}  ({self.path.name})" if self.version else self.path.name


@dataclass
class ScanResult:
    directory: Path
    installs: list[RclipInstall] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    error: str | None = None

    @property
    def valid_installs(self) -> list[RclipInstall]:
        return [i for i in self.installs if i.valid]


def _probe(path: Path, args: list[str], timeout: float = PROBE_TIMEOUT) -> tuple[int, str, str]:
    try:
        proc = subprocess.Popen(
            [str(path), *args],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            start_new_session=True,
        )
    except PermissionError:
        raise ProbeError("Permission denied when starting the file.")
    except FileNotFoundError:
        raise ProbeError("The file does not exist (any more).")
    except OSError as exc:
        if exc.errno == errno.ENOEXEC:
            raise ProbeError("The file is not a program this computer can run (wrong architecture or not an AppImage).")
        raise ProbeError(f"The file could not be started: {exc.strerror or exc}")
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        terminate_group(proc, grace=2)
        proc.communicate()
        raise ProbeError(f"No answer within {int(timeout)} seconds.")
    return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def inspect_appimage(path: Path) -> RclipInstall:
    """Check permissions, then run --version and --help."""
    install = RclipInstall(path=path)
    if not os.access(path, os.X_OK):
        install.problem = (
            "The file is not marked as executable. In Dolphin: right-click the file, choose Properties, "
            "Permissions, and tick 'Is executable'. This application never changes file permissions by itself."
        )
        return install
    try:
        rc, out, err = _probe(path, ["--version"])
    except ProbeError as exc:
        install.problem = str(exc)
        return install
    version = parse_version_output(out) or parse_version_output(err)
    if rc != 0 or version is None:
        detail = (err.strip() or out.strip())[:300]
        install.problem = f"Not a working Rclip (exit code {rc}). " + (f"It said: {detail}. " if detail else "")
        if "fuse" in (err + out).lower():
            install.problem += FUSE_HINT
        return install
    install.version = version
    try:
        rc, out, err = _probe(path, ["--help"])
        install.caps = parse_capabilities(out + "\n" + err)
    except ProbeError as exc:
        install.problem = f"--help failed: {exc}"
        install.version = None
    return install


def scan_directory(directory: Path | str) -> ScanResult:
    """List valid Rclip AppImages in one folder (not recursive).

    Only files whose name contains 'rclip' are executed. Other AppImages in the
    folder are listed as skipped and never started.
    """
    directory = Path(directory)
    result = ScanResult(directory=directory)
    if not directory.is_dir():
        result.error = "The folder does not exist or is not a folder."
        return result
    try:
        entries = sorted(directory.iterdir(), key=lambda p: p.name.lower())
    except OSError as exc:
        result.error = f"The folder cannot be read: {exc.strerror or exc}"
        return result
    for entry in entries:
        if not is_appimage_name(entry.name) or not entry.is_file():
            continue
        if not looks_like_rclip(entry.name):
            result.skipped.append(f"{entry.name}: name does not contain 'rclip', so it was not started")
            continue
        result.installs.append(inspect_appimage(entry))
    result.installs.sort(key=lambda i: (not i.valid, tuple(-n for n in version_key(i.version)), i.path.name.lower()))
    if not result.installs and not result.skipped:
        result.error = "No AppImage files were found in this folder."
    elif not result.valid_installs and not result.error:
        result.error = "No working Rclip AppImage was found in this folder."
    return result


def best_install(installs: list[RclipInstall]) -> RclipInstall | None:
    valid = [i for i in installs if i.valid]
    if not valid:
        return None
    return max(valid, key=lambda i: (version_key(i.version), i.path.name.lower()))
