"""
Sync Activity Page — Chronological timeline of real observed sync & connection events.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.service import ActivityEntry, DesktopSyncService
from app.ui.icons import svg_pixmap
from app.ui.widgets import EmptyState


class ActivityPage(QWidget):
    def __init__(self, service: DesktopSyncService, parent: QWidget | None = None):
        super().__init__(parent)
        self.service = service
        self._entries: list[ActivityEntry] = []
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)

        title = QLabel("Sync Activity")
        title.setObjectName("PageTitle")
        sub = QLabel("Chronological log of uploads, downloads, conflicts, and connectivity events")
        sub.setObjectName("PageSubtitle")
        layout.addWidget(title)
        layout.addWidget(sub)

        # Filters
        filter_row = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter activity by filename or message...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._render)

        self.filter_combo = QComboBox()
        self.filter_combo.addItems(["All Events", "Transfers (Uploads/Downloads)", "Errors & Conflicts", "Connectivity & State"])
        self.filter_combo.currentIndexChanged.connect(self._render)

        filter_row.addWidget(self.search_input, stretch=1)
        filter_row.addSpacing(10)
        filter_row.addWidget(self.filter_combo)
        layout.addLayout(filter_row)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_container = QWidget()
        self.list_container.setObjectName("ScrollContent")
        self.list_container.setMinimumWidth(0)
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(0, 0, 4, 0)
        self.list_layout.setSpacing(8)
        self.list_layout.addStretch()
        self.scroll.setWidget(self.list_container)

        self.empty_state = EmptyState(
            "activity",
            "No activity recorded yet",
            "Real synchronization events—uploads, downloads, conflicts, and connection changes—appear here as they happen.",
        )

        layout.addWidget(self.scroll, stretch=1)
        layout.addWidget(self.empty_state)
        self.empty_state.setVisible(False)

    def refresh(self, entries: list[ActivityEntry]) -> None:
        self._entries = entries
        self._render()

    def _render(self) -> None:
        q = self.search_input.text().strip().lower()
        mode = self.filter_combo.currentText()

        def _matches_mode(e: ActivityEntry) -> bool:
            if mode.startswith("Transfers"):
                return e.kind in ("uploaded", "downloaded", "updated", "deleted")
            if mode.startswith("Errors"):
                return e.kind in ("sync_failed", "conflict")
            if mode.startswith("Connectivity"):
                return e.kind in ("connection_lost", "connection_restored", "paused", "resumed", "sync_completed")
            return True

        filtered = [
            e for e in self._entries
            if _matches_mode(e) and (not q or q in e.title.lower() or q in e.detail.lower())
        ]

        while self.list_layout.count() > 1:
            child = self.list_layout.takeAt(0)
            w = child.widget()
            if w is not None:
                w.hide()
                w.deleteLater()

        has_items = len(filtered) > 0
        self.scroll.setVisible(has_items)
        self.empty_state.setVisible(not has_items)

        icon_map = {
            "uploaded": ("upload", "#2563EB"),
            "downloaded": ("download", "#0284C7"),
            "updated": ("upload", "#16A34A"),
            "deleted": ("conflicts", "#D97706"),
            "sync_completed": ("check", "#16A34A"),
            "sync_failed": ("conflicts", "#DC2626"),
            "conflict": ("conflicts", "#DC2626"),
            "connection_lost": ("offline", "#64748B"),
            "connection_restored": ("check", "#16A34A"),
            "paused": ("pause", "#D97706"),
            "resumed": ("play", "#16A34A"),
        }

        for entry in filtered:
            card = QFrame()
            card.setObjectName("Card")
            row = QHBoxLayout(card)
            row.setContentsMargins(16, 12, 16, 12)
            row.setSpacing(12)

            ic_name, ic_color = icon_map.get(entry.kind, ("activity", "#64748B"))
            ic_lbl = QLabel()
            ic_lbl.setPixmap(svg_pixmap(ic_name, color=ic_color, size=18))

            text_col = QVBoxLayout()
            text_col.setSpacing(2)
            t_lbl = QLabel(entry.title)
            t_lbl.setStyleSheet("font-weight: 600; font-size: 13.5px;")
            d_lbl = QLabel(entry.detail or "—")
            d_lbl.setObjectName("MutedLabel")
            d_lbl.setWordWrap(True)
            text_col.addWidget(t_lbl)
            text_col.addWidget(d_lbl)

            ts_lbl = QLabel(entry.timestamp)
            ts_lbl.setObjectName("MutedLabel")

            row.addWidget(ic_lbl, alignment=Qt.AlignmentFlag.AlignTop)
            row.addLayout(text_col, stretch=1)
            row.addWidget(ts_lbl, alignment=Qt.AlignmentFlag.AlignTop)
            self.list_layout.insertWidget(self.list_layout.count() - 1, card)
