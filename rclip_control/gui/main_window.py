"""Main window of Rclip Control Centre (stages 2–3: search and external viewer)."""
from __future__ import annotations

import shlex
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSpinBox,
    QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget,
)

from ..core import discovery, paths, runner
from ..core.desktop_apps import DesktopApplication, discover_image_viewers, launch_in_viewer
from ..core.config import Config
from .locator_dialog import LocatorDialog
from .workers import ScanWorker, SearchWorker
from .viewer_dialog import ViewerDialog


class MainWindow(QMainWindow):
    def __init__(self, config: Config) -> None:
        super().__init__()
        self.config = config
        self.installs: list[discovery.RclipInstall] = []
        self.current: discovery.RclipInstall | None = None
        self._scan_workers: set[ScanWorker] = set()
        self._search_worker: SearchWorker | None = None
        self.viewer_apps: list[DesktopApplication] = discover_image_viewers()
        self.current_viewer: DesktopApplication | None = None
        self.setWindowTitle("Rclip Control Centre")
        self.resize(900, 720)
        self._build_ui()
        self._build_menu()
        self._apply_config_to_ui()
        QTimer.singleShot(0, self.startup_validate)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        self.setCentralWidget(central)

        # A: Rclip installation (configured once)
        box_a = QGroupBox("Rclip installation (where the Rclip AppImage is stored)")
        grid = QVBoxLayout(box_a)
        row = QHBoxLayout()
        self.install_dir_label = QLabel("")
        self.install_dir_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.find_btn = QPushButton("Find Rclip…")
        self.find_btn.clicked.connect(lambda: self.open_locator())
        row.addWidget(QLabel("Folder:"))
        row.addWidget(self.install_dir_label, 1)
        row.addWidget(self.find_btn)
        grid.addLayout(row)
        row2 = QHBoxLayout()
        self.version_combo = QComboBox()
        self.version_combo.currentIndexChanged.connect(self._on_version_changed)
        row2.addWidget(QLabel("Version:"))
        row2.addWidget(self.version_combo, 1)
        grid.addLayout(row2)
        self.install_status = QLabel("")
        self.install_status.setWordWrap(True)
        grid.addWidget(self.install_status)
        root.addWidget(box_a)

        # B: image collection (changes whenever the user wants)
        box_b = QGroupBox("Image collection to search (your photographs)")
        row = QHBoxLayout(box_b)
        self.collection_edit = QLineEdit()
        self.collection_edit.setReadOnly(True)
        self.collection_edit.setPlaceholderText("No image collection chosen yet")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.choose_collection)
        row.addWidget(self.collection_edit, 1)
        row.addWidget(browse)
        root.addWidget(box_b)

        # query
        row = QHBoxLayout()
        self.query_edit = QLineEdit()
        self.query_edit.setPlaceholderText("Describe the photo, e.g. red squirrel sitting on a branch")
        self.query_edit.setMinimumHeight(40)
        font = self.query_edit.font()
        font.setPointSize(font.pointSize() + 3)
        self.query_edit.setFont(font)
        self.query_edit.returnPressed.connect(self.start_search)
        self.search_btn = QPushButton("Search")
        self.search_btn.setMinimumHeight(40)
        self.search_btn.setDefault(True)
        self.search_btn.clicked.connect(self.start_search)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setMinimumHeight(40)
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self.cancel_search)
        row.addWidget(self.query_edit, 1)
        row.addWidget(self.search_btn)
        row.addWidget(self.cancel_btn)
        root.addLayout(row)

        # options
        row = QHBoxLayout()
        self.top_spin = QSpinBox()
        self.top_spin.setRange(1, 1000)
        self.top_spin.valueChanged.connect(self._on_option_changed)
        self.noindex_check = QCheckBox("Skip indexing (--no-indexing)")
        self.noindex_check.setToolTip("Faster, but only correct if no photos were added, changed or removed since the last search.")
        self.noindex_check.toggled.connect(self._on_option_changed)
        self.raw_check = QCheckBox("Include RAW files (experimental)")
        self.raw_check.toggled.connect(self._on_option_changed)
        row.addWidget(QLabel("Maximum results:"))
        row.addWidget(self.top_spin)
        row.addSpacing(16)
        row.addWidget(self.noindex_check)
        row.addWidget(self.raw_check)
        row.addStretch(1)
        root.addLayout(row)

        # advanced (collapsed)
        self.adv_toggle = QToolButton()
        self.adv_toggle.setText("Advanced options")
        self.adv_toggle.setCheckable(True)
        self.adv_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.adv_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.adv_box = QWidget()
        adv_layout = QVBoxLayout(self.adv_box)
        self.hidden_check = QCheckBox("Include hidden files and folders (--include-hidden)")
        self.hidden_check.toggled.connect(self._on_option_changed)
        adv_layout.addWidget(self.hidden_check)
        self.adv_box.setVisible(False)
        self.adv_toggle.toggled.connect(self._toggle_adv)
        root.addWidget(self.adv_toggle)
        root.addWidget(self.adv_box)

        # output destination (stage 3)
        output_box = QGroupBox("Search result destination")
        output_row = QHBoxLayout(output_box)
        self.output_mode_combo = QComboBox()
        self.output_mode_combo.addItem("Show results in this window", "list")
        self.output_mode_combo.addItem("Open results in external viewer", "viewer")
        self.output_mode_combo.currentIndexChanged.connect(self._on_output_mode_changed)
        self.viewer_name_label = QLabel("No external viewer selected")
        self.viewer_name_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.choose_viewer_btn = QPushButton("Choose viewer…")
        self.choose_viewer_btn.clicked.connect(self.choose_viewer)
        output_row.addWidget(QLabel("After searching:"))
        output_row.addWidget(self.output_mode_combo)
        output_row.addWidget(self.viewer_name_label, 1)
        output_row.addWidget(self.choose_viewer_btn)
        root.addWidget(output_box)

        # progress + status
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        root.addWidget(self.progress)
        root.addWidget(self.status_label)

        # results
        self.count_label = QLabel("")
        root.addWidget(self.count_label)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Score", "File", "Full path"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(1, 260)
        root.addWidget(self.table, 1)
        result_actions = QHBoxLayout()
        self.open_selected_btn = QPushButton("Open selected results in viewer")
        self.open_selected_btn.clicked.connect(self.open_selected_in_viewer)
        self.open_selected_btn.setEnabled(False)
        result_actions.addWidget(self.open_selected_btn)
        result_actions.addStretch(1)
        root.addLayout(result_actions)
        self.table.itemSelectionChanged.connect(self._update_result_actions)

        # rclip messages (collapsed)
        self.log_toggle = QToolButton()
        self.log_toggle.setText("Rclip messages")
        self.log_toggle.setCheckable(True)
        self.log_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.log_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(500)
        self.log.setMaximumHeight(130)
        self.log.setVisible(False)
        self.log_toggle.toggled.connect(self._toggle_log)
        root.addWidget(self.log_toggle)
        root.addWidget(self.log)

    def _build_menu(self) -> None:
        bar = self.menuBar()
        file_menu = bar.addMenu("&File")
        quit_action = QAction("&Quit", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)
        settings = bar.addMenu("&Settings")
        sub = settings.addMenu("&Rclip installation")
        find = QAction("&Find Rclip…", self)
        find.triggered.connect(lambda: self.open_locator())
        manual = QAction("&Choose Rclip folder manually…", self)
        manual.triggered.connect(self.choose_install_manually)
        recheck = QAction("&Re-check installation", self)
        recheck.triggered.connect(self.recheck_installation)
        for action in (find, manual, recheck):
            sub.addAction(action)
        viewer_menu = settings.addMenu("&External image viewer")
        choose_viewer = QAction("&Choose default viewer…", self)
        choose_viewer.triggered.connect(self.choose_viewer)
        refresh_viewers = QAction("&Refresh installed applications", self)
        refresh_viewers.triggered.connect(self.refresh_viewers)
        viewer_menu.addAction(choose_viewer)
        viewer_menu.addAction(refresh_viewers)

    def _apply_config_to_ui(self) -> None:
        for w in (self.top_spin, self.noindex_check, self.raw_check, self.hidden_check):
            w.blockSignals(True)
        self.top_spin.setValue(int(self.config["top"]))
        self.noindex_check.setChecked(bool(self.config["no_indexing"]))
        self.raw_check.setChecked(bool(self.config["raw_support"]))
        self.hidden_check.setChecked(bool(self.config["include_hidden"]))
        for w in (self.top_spin, self.noindex_check, self.raw_check, self.hidden_check):
            w.blockSignals(False)
        self.install_dir_label.setText(self.config["rclip_dir"] or "not set")
        self.collection_edit.setText(self.config["collection_dir"])
        idx = self.output_mode_combo.findData(self.config["output_mode"])
        self.output_mode_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self._refresh_viewer_label()
        self._update_controls()

    # --------------------------------------------------------- external viewer
    def refresh_viewers(self) -> None:
        self.viewer_apps = discover_image_viewers()
        self._refresh_viewer_label()
        self.set_status(f"Found {len(self.viewer_apps)} compatible image application(s).")

    def _refresh_viewer_label(self) -> None:
        desktop_id = self.config["viewer_desktop_id"]
        self.current_viewer = next((a for a in self.viewer_apps if a.desktop_id == desktop_id), None)
        if self.current_viewer is not None:
            self.viewer_name_label.setText(f"Default viewer: {self.current_viewer.name}")
        elif desktop_id:
            self.viewer_name_label.setText(f"Unavailable viewer: {desktop_id}")
        else:
            self.viewer_name_label.setText("No external viewer selected")

    def choose_viewer(self) -> None:
        dlg = ViewerDialog(self, self.config["viewer_desktop_id"])
        if dlg.exec() == ViewerDialog.DialogCode.Accepted and dlg.selected is not None:
            self.config["viewer_desktop_id"] = dlg.selected.desktop_id
            self.viewer_apps = dlg.apps
            self._refresh_viewer_label()
            self._save()
            self.set_status(f"Default image viewer set to {dlg.selected.name}.")

    def _on_output_mode_changed(self, _index: int) -> None:
        self.config["output_mode"] = self.output_mode_combo.currentData() or "list"
        self._save()

    def _update_result_actions(self) -> None:
        selected = bool(self.table.selectionModel() and self.table.selectionModel().selectedRows())
        self.open_selected_btn.setEnabled(selected and not self.busy)

    def open_selected_in_viewer(self) -> None:
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()})
        files = [self.table.item(row, 2).text() for row in rows if self.table.item(row, 2)]
        if files:
            self._open_in_viewer(files)

    def _open_in_viewer(self, files: list[str]) -> None:
        if self.current_viewer is None:
            self._refresh_viewer_label()
        if self.current_viewer is None:
            self._warn(
                "No external viewer selected",
                "Choose an installed image viewer first using Settings → External image viewer → Choose default viewer.",
            )
            self.choose_viewer()
            if self.current_viewer is None:
                return
        try:
            launch_in_viewer(self.current_viewer, files)
        except (OSError, ValueError) as exc:
            self._warn("Could not open images", f"{self.current_viewer.name} could not be started:\\n\\n{exc}")
            return
        self.set_status(f"Sent {len(files)} image(s) to {self.current_viewer.name}.")

    # ------------------------------------------------- message boxes (overridable in tests)
    def _warn(self, title: str, text: str) -> None:
        QMessageBox.warning(self, title, text)

    def _ask_yes_no(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.StandardButton.Yes

    def _ask_locate(self, title: str, text: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Warning, title, text, parent=self)
        locate = box.addButton("Locate again…", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is locate

    # -------------------------------------------------------------- helpers
    def _save(self) -> None:
        err = self.config.save()
        if err:
            self.set_status(err)

    def set_status(self, text: str) -> None:
        self.status_label.setText(text)

    def _toggle_adv(self, on: bool) -> None:
        self.adv_box.setVisible(on)
        self.adv_toggle.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)

    def _toggle_log(self, on: bool) -> None:
        self.log.setVisible(on)
        self.log_toggle.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)

    def _on_option_changed(self, *_args) -> None:
        self.config["top"] = self.top_spin.value()
        self.config["no_indexing"] = self.noindex_check.isChecked()
        self.config["raw_support"] = self.raw_check.isChecked()
        self.config["include_hidden"] = self.hidden_check.isChecked()
        self._save()

    @property
    def busy(self) -> bool:
        return self._search_worker is not None

    def _collection_ok(self) -> bool:
        d = self.config["collection_dir"]
        return bool(d) and Path(d).is_dir()

    def _update_controls(self) -> None:
        ready = self.current is not None and self._collection_ok() and not self.busy
        self.search_btn.setEnabled(ready)
        self.query_edit.setEnabled(not self.busy)
        caps = self.current.caps if self.current else None
        self.raw_check.setEnabled(bool(caps and caps.has("--experimental-raw-support")) and not self.busy)
        self.raw_check.setToolTip("" if self.raw_check.isEnabled() or self.busy else "Not available in the selected Rclip version.")
        self.hidden_check.setEnabled(bool(caps and caps.has("--include-hidden")) and not self.busy)
        self.noindex_check.setEnabled(bool(caps and caps.has("--no-indexing")) and not self.busy)
        self.top_spin.setEnabled(not self.busy)
        self.find_btn.setEnabled(not self.busy)
        self.choose_viewer_btn.setEnabled(not self.busy)
        self.open_selected_btn.setEnabled(
            bool(self.table.selectionModel() and self.table.selectionModel().selectedRows()) and not self.busy
        )

    # --------------------------------------------------- startup / install
    def startup_validate(self) -> None:
        if self.config.load_warning:
            self._warn("Settings", self.config.load_warning)
        directory = self.config["rclip_dir"]
        if not directory:
            self.set_status("Rclip has not been set up yet. Use 'Find Rclip…' to locate it.")
            self.open_locator()
            return
        if not Path(directory).is_dir():
            self.install_status.setText("The saved Rclip folder was not found.")
            if self._ask_locate(
                "Rclip folder not found",
                f"The Rclip folder saved in the settings no longer exists:\n\n{directory}\n\n"
                "It may have been moved or renamed. Do you want to locate it again?",
            ):
                self.open_locator()
            return
        if self.config["collection_dir"] and not self._collection_ok():
            self.set_status(f"The image collection folder is no longer available: {self.config['collection_dir']}. Please choose it again.")
        self._start_scan(Path(directory), "startup")

    def recheck_installation(self) -> None:
        directory = self.config["rclip_dir"]
        if not directory:
            self.open_locator()
        elif not Path(directory).is_dir():
            if self._ask_locate("Rclip folder not found", f"The folder no longer exists:\n\n{directory}"):
                self.open_locator()
        else:
            self._start_scan(Path(directory), "recheck")

    def _start_scan(self, directory: Path, source: str) -> None:
        self.set_status("Checking the Rclip installation…")
        worker = ScanWorker(directory, self)
        self._scan_workers.add(worker)
        worker.scanned.connect(lambda res, s=source: self.apply_scan(res, s))
        worker.finished.connect(lambda w=worker: self._scan_workers.discard(w))
        worker.start()

    def open_locator(self) -> None:
        dlg = LocatorDialog(self, self.config, "Rclip")
        if dlg.exec() == LocatorDialog.DialogCode.Accepted and dlg.chosen is not None:
            self.adopt_install_dir(dlg.chosen)

    def choose_install_manually(self) -> None:
        start = self.config["rclip_dir"] or str(Path.home())
        folder = QFileDialog.getExistingDirectory(self, "Select the folder that contains the Rclip AppImage", start)
        if folder:
            self._start_scan(Path(folder), "manual")

    def adopt_install_dir(self, res: discovery.ScanResult) -> None:
        if not self._check_relation(res.directory, self.config["collection_dir"], installing=True):
            return
        self.config["rclip_dir"] = str(res.directory)
        self.config["selected_appimage"] = ""
        self.config["declined_switch"] = ""
        self._save()
        self.apply_scan(res, "locator")

    def apply_scan(self, res: discovery.ScanResult, source: str) -> None:
        if source == "manual":
            if not res.valid_installs:
                self._warn("No usable Rclip found", self._describe_problems(res))
                return
            if not self._check_relation(res.directory, self.config["collection_dir"], installing=True):
                return
            self.config["rclip_dir"] = str(res.directory)
            self.config["selected_appimage"] = ""
            self.config["declined_switch"] = ""
            self._save()
        self.install_dir_label.setText(self.config["rclip_dir"] or str(res.directory))
        self.installs = res.valid_installs
        self.version_combo.blockSignals(True)
        self.version_combo.clear()
        for inst in self.installs:
            self.version_combo.addItem(inst.label, str(inst.path))
        self.version_combo.blockSignals(False)

        if not self.installs:
            self._set_current(None)
            self.install_status.setText("No working Rclip found in the saved folder.")
            if self._ask_locate("Rclip is not usable", self._describe_problems(res) + "\n\nDo you want to locate Rclip again?"):
                self.open_locator()
            return

        wanted = self.config["selected_appimage"]
        match = next((i for i in self.installs if i.path.name == wanted), None)
        best = discovery.best_install(self.installs)
        if match is not None:
            self._select(match, save=False)
            newer = best is not None and discovery.version_key(best.version) > discovery.version_key(match.version)
            if newer and self.config["declined_switch"] != str(best.path):
                if self._ask_yes_no(
                    "New Rclip version found",
                    f"Rclip {best.version} ({best.path.name}) was found next to your selected version "
                    f"{match.version}.\n\nDo you want to switch to the new version?\n"
                    "The old version stays in its folder; nothing is deleted.",
                ):
                    self._select(best, save=True)
                else:
                    self.config["declined_switch"] = str(best.path)
                    self._save()
        elif not wanted or source in ("locator", "manual"):
            self._select(best, save=True)
        else:
            if self._ask_yes_no(
                "Selected Rclip version not found",
                f"The previously selected file '{wanted}' is no longer in the folder.\n\n"
                f"Use {best.label} instead?",
            ):
                self._select(best, save=True)
            else:
                self._set_current(None)
                self.install_status.setText("No Rclip version is selected. Choose one in the Version list.")
        if self.current is not None and self.status_label.text().startswith("Checking"):
            self.set_status("")

    def _describe_problems(self, res: discovery.ScanResult) -> str:
        lines = [f"Folder: {res.directory}"]
        if res.error:
            lines.append(res.error)
        for inst in res.installs:
            lines.append(f"• {inst.path.name}: {inst.problem}")
        lines += [f"• {s}" for s in res.skipped]
        return "\n".join(lines)

    def _select(self, inst: discovery.RclipInstall, save: bool) -> None:
        idx = self.version_combo.findData(str(inst.path))
        self.version_combo.blockSignals(True)
        self.version_combo.setCurrentIndex(idx)
        self.version_combo.blockSignals(False)
        self._set_current(inst)
        if save:
            self.config["selected_appimage"] = inst.path.name
            self._save()

    def _on_version_changed(self, index: int) -> None:
        path = self.version_combo.itemData(index)
        inst = next((i for i in self.installs if str(i.path) == path), None)
        if inst is not None:
            self._set_current(inst)
            self.config["selected_appimage"] = inst.path.name
            self._save()

    def _set_current(self, inst: discovery.RclipInstall | None) -> None:
        self.current = inst
        if inst is None or inst.caps is None:
            self.install_status.setText(self.install_status.text() if inst is None else "")
        else:
            fmt = inst.caps.machine_format() or "none"
            extras = [n for flag, n in (("--experimental-raw-support", "RAW"), ("--interactive", "interactive mode"),
                                        ("--include-hidden", "hidden files")) if inst.caps.has(flag)]
            self.install_status.setText(
                f"Ready: Rclip {inst.version}. Result format used: {fmt}. Also supported: {', '.join(extras) or 'nothing extra'}."
            )
        self._update_controls()

    # ---------------------------------------------------------- collection
    def _check_relation(self, install_dir, collection_dir, installing: bool) -> bool:
        rel = paths.directory_relation(install_dir, collection_dir)
        if rel is None:
            return True
        if rel == "same":
            self._warn(
                "Same folder selected twice",
                "The Rclip installation folder and the image collection folder must be two different folders.\n\n"
                "The Rclip folder holds the program; the image collection holds your photographs.",
            )
            return False
        if rel == "collection_contains_install":
            text = "The image collection folder contains the Rclip installation folder."
        else:
            text = "The Rclip installation folder contains the image collection folder."
        return self._ask_yes_no("Folders overlap", text + "\n\nThey are meant to be separate. Do you want to continue anyway?")

    def choose_collection(self) -> None:
        pictures = Path.home() / "Pictures"
        start = self.config["collection_dir"] or str(pictures if pictures.is_dir() else Path.home())
        folder = QFileDialog.getExistingDirectory(self, "Choose the image collection to search", start)
        if folder:
            self.set_collection(folder)

    def set_collection(self, folder: str) -> None:
        if not self._check_relation(self.config["rclip_dir"], folder, installing=False):
            return
        self.config["collection_dir"] = folder
        self.collection_edit.setText(folder)
        self._save()
        self.set_status("")
        self._update_controls()

    # -------------------------------------------------------------- search
    def start_search(self) -> None:
        if self.busy:
            return
        if self.current is None or self.current.caps is None:
            self._warn("Rclip not ready", "No working Rclip is selected. Use Settings → Rclip installation → Find Rclip.")
            return
        if not self._collection_ok():
            self._warn("No image collection", "Please choose an existing image collection folder first.")
            return
        query = self.query_edit.text()
        if not query.strip():
            self.query_edit.setFocus()
            self.set_status("Please enter a search query.")
            return
        req = runner.SearchRequest(
            appimage=self.current.path, caps=self.current.caps, collection=Path(self.config["collection_dir"]),
            query=query, top=self.top_spin.value(), no_indexing=self.noindex_check.isChecked(),
            raw=self.raw_check.isChecked(), include_hidden=self.hidden_check.isChecked(),
        )
        self.table.setRowCount(0)
        self.count_label.setText("")
        self.log.clear()
        self.progress.setRange(0, 0)
        self.progress.setVisible(True)
        self.set_status("Searching…")
        self.cancel_btn.setVisible(True)
        worker = SearchWorker(req, self)
        worker.progress.connect(self._on_progress)
        worker.result_ready.connect(self._on_result)
        self._search_worker = worker
        self._update_controls()
        worker.start()

    def cancel_search(self) -> None:
        if self._search_worker is not None:
            self.cancel_btn.setEnabled(False)
            self.set_status("Cancelling…")
            self._search_worker.cancel()

    def _on_progress(self, line: str) -> None:
        prog = runner.parse_progress(line)
        if prog:
            done, total = prog
            self.progress.setRange(0, total)
            self.progress.setValue(done)
            self.set_status(f"Indexing images: {done} of {total}")
        else:
            self.log.appendPlainText(line)
            self.set_status(line)

    def _on_result(self, res: runner.SearchResult) -> None:
        worker, self._search_worker = self._search_worker, None
        if worker is not None:
            worker.wait(5000)
            worker.deleteLater()
        self.progress.setVisible(False)
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setEnabled(True)
        if res.command:
            self.log.appendPlainText("Command: " + shlex.join(res.command))
        notes = " ".join(res.notes)
        if res.cancelled:
            self.set_status("Search cancelled.")
        elif res.error:
            self.set_status("The search failed.")
            self._warn("Search failed", res.error)
        else:
            self._fill_table(res.hits)
            n = len(res.hits)
            self.count_label.setText(f"{n} result{'s' if n != 1 else ''} in {res.elapsed:.1f} s")
            self.set_status(("No matching images were returned. " if n == 0 else "") + notes)
            if n and self.config["output_mode"] == "viewer":
                self._open_in_viewer([hit.path for hit in res.hits])
        self._update_controls()

    def _fill_table(self, hits: list[runner.Hit]) -> None:
        self.table.setRowCount(len(hits))
        for row, hit in enumerate(hits):
            score = QTableWidgetItem("" if hit.score is None else f"{hit.score:.3f}")
            score.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            name = QTableWidgetItem(Path(hit.path).name)
            full = QTableWidgetItem(hit.path)
            for item in (name, full):
                item.setToolTip(hit.path)
            self.table.setItem(row, 0, score)
            self.table.setItem(row, 1, name)
            self.table.setItem(row, 2, full)

    def closeEvent(self, event) -> None:
        if self._search_worker is not None:
            self._search_worker.cancel()
            self._search_worker.wait(10000)
        for w in list(self._scan_workers):
            w.wait(10000)
        super().closeEvent(event)
