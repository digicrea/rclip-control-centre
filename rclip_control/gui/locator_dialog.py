"""Settings → Rclip installation → Find Rclip…"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from ..core import discovery, locator
from ..core.config import Config
from .workers import LocateWorker, ScanWorker

PATH_ROLE = Qt.ItemDataRole.UserRole


class LocatorDialog(QDialog):
    def __init__(self, parent, config: Config, name: str = "Rclip") -> None:
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("Find Rclip")
        self.resize(760, 560)
        self.chosen: discovery.ScanResult | None = None
        self._worker: LocateWorker | ScanWorker | None = None

        layout = QVBoxLayout(self)
        intro = QLabel(
            "Type the name of the folder that contains the Rclip AppImage and press Search.\n"
            "Only the places ticked below are searched. System folders, hidden folders, "
            "network drives and mounted devices of type FUSE are never searched automatically."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        row = QHBoxLayout()
        self.name_edit = QLineEdit(name)
        self.name_edit.setPlaceholderText("Folder name, e.g. Rclip")
        self.name_edit.returnPressed.connect(self.start_search)
        self.search_btn = QPushButton("Search")
        self.search_btn.clicked.connect(self.start_search)
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop)
        row.addWidget(QLabel("Folder name:"))
        row.addWidget(self.name_edit, 1)
        row.addWidget(self.search_btn)
        row.addWidget(self.stop_btn)
        layout.addLayout(row)

        layout.addWidget(QLabel("Places to search:"))
        self.roots_list = QListWidget()
        self.roots_list.setMaximumHeight(110)
        layout.addWidget(self.roots_list)
        roots_row = QHBoxLayout()
        add_btn = QPushButton("Add search location…")
        add_btn.clicked.connect(self.add_location)
        browse_btn = QPushButton("Browse for the Rclip folder directly…")
        browse_btn.clicked.connect(self.browse_direct)
        roots_row.addWidget(add_btn)
        roots_row.addWidget(browse_btn)
        roots_row.addStretch(1)
        layout.addLayout(roots_row)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Folder", "Result", "Versions found"])
        self.tree.setRootIsDecorated(False)
        self.tree.setColumnWidth(0, 330)
        self.tree.setColumnWidth(1, 200)
        self.tree.itemSelectionChanged.connect(self._update_ok)
        self.tree.itemDoubleClicked.connect(lambda *_: self.accept() if self._selected_valid() else None)
        layout.addWidget(self.tree, 1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.ok_btn = self.buttons.addButton("Use this folder", QDialogButtonBox.ButtonRole.AcceptRole)
        self.ok_btn.setEnabled(False)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        seen = locator.default_roots() + [Path(p) for p in config["extra_search_roots"]]
        self.set_roots(seen)

    # -- roots ------------------------------------------------------------
    def set_roots(self, roots: list[Path]) -> None:
        self.roots_list.clear()
        for root in roots:
            self._add_root(Path(root))

    def _add_root(self, root: Path) -> None:
        for i in range(self.roots_list.count()):
            if self.roots_list.item(i).data(PATH_ROLE) == str(root):
                return
        item = QListWidgetItem(str(root))
        item.setData(PATH_ROLE, str(root))
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked)
        self.roots_list.addItem(item)

    def checked_roots(self) -> list[Path]:
        return [
            Path(self.roots_list.item(i).data(PATH_ROLE))
            for i in range(self.roots_list.count())
            if self.roots_list.item(i).checkState() == Qt.CheckState.Checked
        ]

    def add_location(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Add a place to search", str(Path.home()))
        if not folder:
            return
        self._add_root(Path(folder))
        extra = list(self.config["extra_search_roots"])
        if folder not in extra:
            extra.append(folder)
            self.config["extra_search_roots"] = extra
            self.config.save()

    # -- searching --------------------------------------------------------
    def _busy(self, busy: bool) -> None:
        self.search_btn.setEnabled(not busy)
        self.stop_btn.setEnabled(busy)

    def start_search(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        name = self.name_edit.text().strip()
        roots = self.checked_roots()
        if not name:
            self.status.setText("Please type a folder name.")
            return
        if not roots:
            self.status.setText("Tick at least one place to search, or add one.")
            return
        self.tree.clear()
        self._update_ok()
        worker = LocateWorker(name, roots, self)
        worker.status.connect(lambda t: self.status.setText(t))
        worker.scanned.connect(self._add_result)
        worker.finished_all.connect(self._search_done)
        self._worker = worker
        self._busy(True)
        worker.start()

    def stop(self) -> None:
        if isinstance(self._worker, LocateWorker):
            self._worker.cancel()
            self.status.setText("Stopping…")

    def _search_done(self, count: int, cancelled: bool) -> None:
        self._busy(False)
        if cancelled:
            self.status.setText(f"Search stopped. {count} candidate folder(s) found so far.")
        elif count == 0:
            self.status.setText(
                "No folder with that name was found in the ticked places. Add the folder that contains it "
                "with 'Add search location…', or use 'Browse for the Rclip folder directly…'."
            )
        else:
            self.status.setText(f"Search finished: {count} candidate folder(s). Select a valid one and press 'Use this folder'.")
        self._worker = None

    def browse_direct(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select the folder that contains the Rclip AppImage", str(Path.home()))
        if not folder or (self._worker is not None and self._worker.isRunning()):
            return
        self.status.setText(f"Checking {folder} …")
        worker = ScanWorker(Path(folder), self)
        worker.scanned.connect(self._direct_scanned)
        self._worker = worker
        self._busy(True)
        self.stop_btn.setEnabled(False)
        worker.start()

    def _direct_scanned(self, res: discovery.ScanResult) -> None:
        self._busy(False)
        self._worker = None
        self._add_result(res)
        self.status.setText("Checked the folder you selected.")

    def _add_result(self, res: discovery.ScanResult) -> None:
        valid = res.valid_installs
        if valid:
            summary = f"Valid: Rclip {valid[0].version}" + (f" (+{len(valid) - 1} more)" if len(valid) > 1 else "")
        else:
            summary = "Not usable: " + (res.error or "see tooltip")
        item = QTreeWidgetItem([str(res.directory), summary, ", ".join(i.version for i in valid)])
        item.setData(0, PATH_ROLE, str(res.directory))
        item.setData(1, PATH_ROLE, res)
        lines = [f"{i.path.name}: " + (f"Rclip {i.version}" if i.valid else i.problem or "invalid") for i in res.installs]
        lines += res.skipped
        item.setToolTip(0, "\n".join(lines) or str(res.directory))
        item.setToolTip(1, "\n".join(lines) or (res.error or ""))
        if not valid:
            for col in range(3):
                item.setForeground(col, self.palette().color(self.palette().ColorGroup.Disabled, self.palette().ColorRole.Text))
        self.tree.addTopLevelItem(item)
        if valid and self.tree.topLevelItemCount() == 1:
            self.tree.setCurrentItem(item)

    # -- selection --------------------------------------------------------
    def _selected_valid(self) -> discovery.ScanResult | None:
        items = self.tree.selectedItems()
        if not items:
            return None
        res = items[0].data(1, PATH_ROLE)
        return res if isinstance(res, discovery.ScanResult) and res.valid_installs else None

    def _update_ok(self) -> None:
        self.ok_btn.setEnabled(self._selected_valid() is not None)

    def accept(self) -> None:
        res = self._selected_valid()
        if res is None:
            return
        self.chosen = res
        self._shutdown()
        super().accept()

    def reject(self) -> None:
        self._shutdown()
        super().reject()

    def _shutdown(self) -> None:
        if isinstance(self._worker, LocateWorker):
            self._worker.cancel()
        if self._worker is not None:
            self._worker.wait(10000)
