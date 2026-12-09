"""Picker for installed image-viewing applications."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QPushButton, QVBoxLayout,
)

from ..core.desktop_apps import DesktopApplication, discover_image_viewers

APP_ROLE = Qt.ItemDataRole.UserRole


class ViewerDialog(QDialog):
    def __init__(self, parent=None, selected_id: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle("Choose external image viewer")
        self.resize(560, 480)
        self.selected: DesktopApplication | None = None
        self.apps = discover_image_viewers()

        layout = QVBoxLayout(self)
        intro = QLabel(
            "Search installed desktop applications that advertise support for image files. "
            "Select an application to use as the default external viewer."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search applications, e.g. gThumb or Gwenview")
        self.search_edit.textChanged.connect(self._filter)
        layout.addWidget(self.search_edit)

        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda *_: self.accept() if self._selected() else None)
        layout.addWidget(self.list, 1)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        row = QHBoxLayout()
        refresh = QPushButton("Refresh application list")
        refresh.clicked.connect(self.refresh)
        row.addWidget(refresh)
        row.addStretch(1)
        layout.addLayout(row)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.use_btn = self.buttons.addButton("Use selected viewer", QDialogButtonBox.ButtonRole.AcceptRole)
        self.use_btn.setEnabled(False)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self.list.itemSelectionChanged.connect(self._update)
        self._populate(selected_id)

    def _populate(self, selected_id: str = "") -> None:
        self.list.clear()
        selected_item = None
        for app in self.apps:
            item = QListWidgetItem(QIcon.fromTheme(app.icon) if app.icon else QIcon(), app.name)
            item.setData(APP_ROLE, app.desktop_id)
            item.setToolTip(f"{app.name}\n{app.desktop_file}")
            self.list.addItem(item)
            if app.desktop_id == selected_id:
                selected_item = item
        if selected_item is not None:
            self.list.setCurrentItem(selected_item)
        self._filter(self.search_edit.text())
        self.status.setText(
            f"{len(self.apps)} compatible image application(s) found."
            if self.apps else
            "No compatible image applications were found. Install an image viewer or check its desktop entry."
        )
        self._update()

    def _filter(self, text: str) -> None:
        needle = text.casefold().strip()
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setHidden(bool(needle) and needle not in item.text().casefold())
        self._update()

    def _selected(self) -> DesktopApplication | None:
        items = self.list.selectedItems()
        if not items:
            return None
        desktop_id = items[0].data(APP_ROLE)
        return next((app for app in self.apps if app.desktop_id == desktop_id), None)

    def _update(self) -> None:
        app = self._selected()
        self.use_btn.setEnabled(app is not None and not self.list.currentItem().isHidden() if self.list.currentItem() else False)

    def refresh(self) -> None:
        self.apps = discover_image_viewers()
        self._populate()

    def accept(self) -> None:
        app = self._selected()
        if app is None:
            return
        self.selected = app
        super().accept()
