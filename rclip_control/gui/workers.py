"""Background threads so the window never freezes (the only Qt-threading code)."""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from ..core import discovery, locator, runner


class ScanWorker(QThread):
    """Checks one folder for working Rclip AppImages (runs --version / --help)."""
    scanned = Signal(object)  # discovery.ScanResult

    def __init__(self, directory: Path, parent=None) -> None:
        super().__init__(parent)
        self.directory = Path(directory)

    def run(self) -> None:
        self.scanned.emit(discovery.scan_directory(self.directory))


class LocateWorker(QThread):
    """Searches the chosen roots for folders by name and verifies every candidate."""
    status = Signal(str)
    scanned = Signal(object)  # discovery.ScanResult for one candidate folder
    finished_all = Signal(int, bool)  # number of candidates, cancelled

    def __init__(self, name: str, roots: list[Path], parent=None) -> None:
        super().__init__(parent)
        self.name = name
        self.roots = roots
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        count = 0
        for folder in locator.find_folders(
            self.name, self.roots, cancel=self.cancel_event,
            on_visit=lambda p: self.status.emit(f"Searching {p}"),
        ):
            self.status.emit(f"Checking {folder}")
            self.scanned.emit(discovery.scan_directory(folder))
            count += 1
        self.finished_all.emit(count, self.cancel_event.is_set())


class SearchWorker(QThread):
    progress = Signal(str)
    result_ready = Signal(object)  # runner.SearchResult

    def __init__(self, request: runner.SearchRequest, parent=None) -> None:
        super().__init__(parent)
        self.request = request
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        self.result_ready.emit(
            runner.search(self.request, on_stderr=self.progress.emit, cancel=self.cancel_event)
        )
