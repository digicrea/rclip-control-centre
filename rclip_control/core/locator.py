"""Search for a folder by name in user-accessible places (no Qt).

Safety rules: never starts at '/', never descends into system directories,
hidden folders or network/FUSE mounts, and never follows symbolic links.
"""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path
from typing import Callable, Iterable, Iterator

SYSTEM_DIRS = {
    "/proc", "/sys", "/dev", "/run", "/boot", "/etc", "/usr", "/bin", "/sbin",
    "/lib", "/lib32", "/lib64", "/libx32", "/var", "/snap", "/tmp", "/lost+found",
}
SKIP_NAMES = {"node_modules", "__pycache__", "site-packages"}
NETWORK_FSTYPES = {
    "nfs", "nfs4", "cifs", "smb3", "smbfs", "afs", "ceph", "glusterfs", "9p",
    "davfs", "davfs2", "sshfs", "lustre", "ncpfs",
}


def default_roots() -> list[Path]:
    home = Path.home()
    candidates = [home, home / "Documents", home / "Downloads", home / "Applications"]
    return [p for p in candidates if p.is_dir()]


def _unescape_mount(text: str) -> str:
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), text)


def parse_mountinfo(text: str) -> set[str]:
    """Mount points of network and FUSE file systems from /proc/self/mountinfo.

    'fuseblk' (local NTFS drives) is deliberately not blocked.
    """
    blocked: set[str] = set()
    for line in text.splitlines():
        left, sep, right = line.partition(" - ")
        if not sep:
            continue
        fields = left.split()
        rfields = right.split()
        if len(fields) < 5 or not rfields:
            continue
        fstype = rfields[0]
        if fstype in NETWORK_FSTYPES or fstype.startswith("fuse."):
            blocked.add(_unescape_mount(fields[4]))
    return blocked


def blocked_mounts() -> set[str]:
    try:
        return parse_mountinfo(Path("/proc/self/mountinfo").read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return set()


def dedupe_roots(roots: Iterable[Path]) -> list[Path]:
    """Drop roots that lie inside another root (they would be scanned twice)."""
    resolved: list[Path] = []
    for r in roots:
        try:
            rp = Path(r).resolve()
        except OSError:
            continue
        if rp.is_dir() and rp not in resolved:
            resolved.append(rp)
    return [r for r in resolved if not any(r != o and r.is_relative_to(o) for o in resolved)]


def find_folders(
    name: str,
    roots: Iterable[Path],
    *,
    max_depth: int = 6,
    cancel: threading.Event | None = None,
    blocked: set[str] | None = None,
    on_visit: Callable[[str], None] | None = None,
) -> Iterator[Path]:
    """Yield folders whose name contains `name` (case-insensitive)."""
    needle = name.strip().lower()
    if not needle:
        return
    blocked = blocked_mounts() if blocked is None else blocked
    seen: set[Path] = set()
    for root in dedupe_roots(roots):
        stack: list[tuple[Path, int]] = [(root, 0)]
        while stack:
            if cancel is not None and cancel.is_set():
                return
            current, depth = stack.pop()
            if on_visit:
                on_visit(str(current))
            try:
                with os.scandir(current) as it:
                    entries = sorted(it, key=lambda e: e.name.lower())
            except OSError:
                continue
            for entry in entries:
                try:
                    if not entry.is_dir(follow_symlinks=False):
                        continue
                except OSError:
                    continue
                child = Path(entry.path)
                if entry.name.startswith(".") or entry.name in SKIP_NAMES:
                    continue
                if str(child) in SYSTEM_DIRS or str(child) in blocked:
                    continue
                if needle in entry.name.lower():
                    if child not in seen:
                        seen.add(child)
                        yield child
                    continue                    # do not look inside a match
                if depth + 1 < max_depth:
                    stack.append((child, depth + 1))
