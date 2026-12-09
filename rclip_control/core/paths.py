"""Guards that keep the two directory settings apart (no Qt)."""
from __future__ import annotations

from pathlib import Path


def directory_relation(install_dir: str | Path, collection_dir: str | Path) -> str | None:
    """Return None, 'same', 'collection_contains_install' or 'install_contains_collection'."""
    if not install_dir or not collection_dir:
        return None
    try:
        a = Path(install_dir).resolve()
        b = Path(collection_dir).resolve()
    except OSError:
        return None
    if a == b:
        return "same"
    if a.is_relative_to(b):
        return "collection_contains_install"
    if b.is_relative_to(a):
        return "install_contains_collection"
    return None
