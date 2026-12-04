"""
My Files Page — Clean file-list view of the local sync folder with search and status badges.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.service import DesktopSyncService
from app.ui.icons import file_type_icon
from app.ui.widgets import EmptyState, StatusBadge, format_bytes, make_button


class FilesPage(QWidget):
    def __init__(self, service: DesktopSyncService, parent: QWidget | None = None):
        super().__init__(parent)
        self.service = service
        self._all_items: list[dict] = []
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)

        # Header
        hdr = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(3)
        title = QLabel("My Files")
        title.setObjectName("PageTitle")
        self.folder_sub = QLabel("")
        self.folder_sub.setObjectName("PageSubtitle")
        t_col.addWidget(title)
        t_col.addWidget(self.folder_sub)

        self.refresh_btn = make_button("Refresh", "SecondaryBtn", icon_name="sync", icon_color="#475569")
        self.open_folder_btn = make_button("Open Local Folder", "PrimaryBtn", icon_name="folder", icon_color="#FFFFFF")
        self.refresh_btn.clicked.connect(self.reload_files)
        self.open_folder_btn.clicked.connect(self._open_folder)

        hdr.addLayout(t_col)
        hdr.addStretch()
        hdr.addWidget(self.refresh_btn)
        hdr.addWidget(self.open_folder_btn)
        layout.addLayout(hdr)

        # Search Bar
        search_row = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search files by name, path, or sync status...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._apply_filter)
        self.count_lbl = QLabel("0 files")
        self.count_lbl.setObjectName("MutedLabel")
        search_row.addWidget(self.search_input, stretch=1)
        search_row.addSpacing(12)
        search_row.addWidget(self.count_lbl)
        layout.addLayout(search_row)

        # Table
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Name", "Type", "Size", "Last Modified", "Sync Status"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.doubleClicked.connect(self._open_selected_row)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(4, 155)

        self.empty_state = EmptyState(
            "folder",
            "No files in your sync folder",
            "Drop files into your local VaultCloud folder or wait for cloud sync to download items.",
        )

        layout.addWidget(self.table, stretch=1)
        layout.addWidget(self.empty_state)
        self.empty_state.setVisible(False)

    def reload_files(self) -> None:
        self.folder_sub.setText(self.service.get_sync_folder())
        self._all_items = self.service.list_local_files()
        self._apply_filter()

    def _apply_filter(self) -> None:
        q = self.search_input.text().strip().lower()
        filtered = [
            it for it in self._all_items
            if not q
            or q in it["name"].lower()
            or q in it["rel_path"].lower()
            or q in it["status"].lower()
        ]

        self.count_lbl.setText(f"{len(filtered)} item(s)")
        has_rows = len(filtered) > 0
        self.table.setVisible(has_rows)
        self.empty_state.setVisible(not has_rows)

        self.table.setRowCount(len(filtered))
        for row_idx, item in enumerate(filtered):
            self.table.setRowHeight(row_idx, 46)
            name_item = QTableWidgetItem(item["rel_path"])
            name_item.setIcon(file_type_icon(item["file_type"]))
            name_item.setToolTip(item["abs_path"])
            name_item.setData(Qt.ItemDataRole.UserRole, item["abs_path"])

            type_item = QTableWidgetItem(item["file_type"])
            size_item = QTableWidgetItem(format_bytes(item["size_bytes"]))
            mod_item = QTableWidgetItem(item["modified"])

            self.table.setItem(row_idx, 0, name_item)
            self.table.setItem(row_idx, 1, type_item)
            self.table.setItem(row_idx, 2, size_item)
            self.table.setItem(row_idx, 3, mod_item)

            badge_holder = QWidget()
            badge_holder.setStyleSheet("background: transparent;")
            b_lay = QHBoxLayout(badge_holder)
            b_lay.setContentsMargins(6, 2, 6, 2)
            b_lay.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            b_lay.addWidget(StatusBadge(item["status"]))
            self.table.setCellWidget(row_idx, 4, badge_holder)

    def _open_selected_row(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        item = self.table.item(row, 0)
        if not item:
            return
        abs_p = item.data(Qt.ItemDataRole.UserRole)
        ok, err = self.service.open_local_file(abs_p)
        if not ok:
            QMessageBox.warning(self, "Open File", err)

    def _open_folder(self) -> None:
        ok, err = self.service.open_sync_folder()
        if not ok:
            QMessageBox.warning(self, "Open Folder", err)
