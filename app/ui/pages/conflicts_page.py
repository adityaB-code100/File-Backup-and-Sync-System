"""
Conflict Management Page — Dedicated screen for inspecting and safely resolving sync conflicts.
"""

from __future__ import annotations

import threading
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.service import DesktopSyncService
from app.ui.icons import svg_pixmap
from app.ui.widgets import EmptyState, FlowLayout, StatusBadge, format_timestamp, make_button


class _ConflictSignals(QObject):
    action_done = Signal(bool, str)


class ConflictsPage(QWidget):
    def __init__(self, service: DesktopSyncService, parent: QWidget | None = None):
        super().__init__(parent)
        self.service = service
        self._signals = _ConflictSignals()
        self._signals.action_done.connect(self._on_action_done)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)

        title = QLabel("Conflicts")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "When a file is edited both locally and on the web at the same time, VaultCloud preserves both copies safely."
        )
        sub.setObjectName("PageSubtitle")
        sub.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(sub)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_container = QWidget()
        self.list_container.setObjectName("ScrollContent")
        self.list_container.setMinimumWidth(0)
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(0, 0, 4, 0)
        self.list_layout.setSpacing(12)
        self.list_layout.addStretch()
        self.scroll.setWidget(self.list_container)

        self.empty_state = EmptyState(
            "check",
            "No sync conflicts",
            "All synchronized files match between this computer and your VaultCloud account.",
        )

        layout.addWidget(self.scroll, stretch=1)
        layout.addWidget(self.empty_state)
        self.empty_state.setVisible(False)

    def refresh(self) -> None:
        conflicts = self.service.list_conflicts()

        while self.list_layout.count() > 1:
            child = self.list_layout.takeAt(0)
            w = child.widget()
            if w is not None:
                w.hide()
                w.deleteLater()

        has_conflicts = len(conflicts) > 0
        self.scroll.setVisible(has_conflicts)
        self.empty_state.setVisible(not has_conflicts)

        for item in conflicts:
            card = QFrame()
            card.setObjectName("Card")
            v = QVBoxLayout(card)
            v.setContentsMargins(18, 16, 18, 16)
            v.setSpacing(10)

            top = QHBoxLayout()
            ic = QLabel()
            ic.setPixmap(svg_pixmap("conflicts", color="#DC2626", size=20))
            name_lbl = QLabel(item["name"])
            name_lbl.setStyleSheet("font-size: 15px; font-weight: 700;")
            name_lbl.setToolTip(item["abs_path"])
            badge = StatusBadge("Conflict")
            top.addWidget(ic)
            top.addWidget(name_lbl, stretch=1)
            top.addWidget(badge)
            v.addLayout(top)

            ver_info = f"Cloud version: v{item['cloud_version']}" if item.get("cloud_version") else "Local conflict copy (unlinked)"
            meta = QLabel(
                f"Original path: {item['original_path']}   •   "
                f"Detected: {format_timestamp(item['detected_at'])}   •   {ver_info}"
            )
            meta.setObjectName("MutedLabel")
            meta.setWordWrap(True)
            v.addWidget(meta)

            err_lbl = QLabel(item["error_message"])
            err_lbl.setObjectName("SecondaryLabel")
            err_lbl.setWordWrap(True)
            v.addWidget(err_lbl)

            btn_row = FlowLayout(spacing=8)
            open_btn = make_button("Open File", "SecondaryBtn", icon_name="file_generic", icon_color="#475569")
            reveal_btn = make_button("Show in Explorer", "SecondaryBtn", icon_name="folder", icon_color="#475569")
            keep_btn = make_button(
                "Keep Both && Mark Resolved", "PrimaryBtn", icon_name="check", icon_color="#FFFFFF",
                tooltip="Preserves both files and clears the conflict badge",
            )
            upload_btn = make_button(
                "Upload Local Copy to Cloud", "SecondaryBtn", icon_name="upload", icon_color="#2563EB",
                tooltip="Uploads this conflict copy to VaultCloud without deleting the existing cloud file",
            )

            open_btn.clicked.connect(lambda _=False, p=item["abs_path"]: self._open_file(p))
            reveal_btn.clicked.connect(lambda _=False, p=item["abs_path"]: self._reveal_file(p))
            keep_btn.clicked.connect(lambda _=False, it=item: self._keep_both(it))
            upload_btn.clicked.connect(lambda _=False, it=item: self._upload_copy(it))

            for b in (open_btn, reveal_btn, keep_btn, upload_btn):
                btn_row.addWidget(b)
            v.addLayout(btn_row)

            self.list_layout.insertWidget(self.list_layout.count() - 1, card)

    def _open_file(self, path: str) -> None:
        ok, err = self.service.open_local_file(path)
        if not ok:
            QMessageBox.warning(self, "Open File", err)

    def _reveal_file(self, path: str) -> None:
        ok, err = self.service.reveal_in_explorer(path)
        if not ok:
            QMessageBox.warning(self, "Explorer", err)

    def _keep_both(self, item: dict) -> None:
        ok, msg = self.service.resolve_conflict_keep_both(item)
        if ok:
            QMessageBox.information(self, "Conflict Resolved", msg)
            self.refresh()
        else:
            QMessageBox.warning(self, "Error", msg)

    def _upload_copy(self, item: dict) -> None:
        reply = QMessageBox.question(
            self,
            "Upload Conflict Copy",
            f"Upload '{item['name']}' to VaultCloud as a separate cloud file?\n\n"
            "Your existing cloud file and local file will both remain intact.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        def _worker():
            ok, msg = self.service.resolve_conflict_upload_as_new_version(item)
            self._signals.action_done.emit(ok, msg)

        threading.Thread(target=_worker, daemon=True, name="VaultCloudConflictUpload").start()

    def _on_action_done(self, ok: bool, msg: str) -> None:
        if ok:
            QMessageBox.information(self, "Upload Complete", msg)
            self.refresh()
        else:
            QMessageBox.warning(self, "Upload Failed", msg)
