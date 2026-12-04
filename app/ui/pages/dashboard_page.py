"""
Dashboard Page — Welcome banner, quick actions, live status, KPI cards, and recent activity.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.service import ActivityEntry, DesktopSyncService, SyncSnapshot
from app.ui.icons import svg_pixmap
from app.ui.widgets import (
    EmptyState,
    FlowLayout,
    StatCard,
    StatusBadge,
    format_bytes,
    format_timestamp,
    make_button,
)


class DashboardPage(QWidget):
    navigate_requested = Signal(str)

    def __init__(self, service: DesktopSyncService, parent: QWidget | None = None):
        super().__init__(parent)
        self.service = service
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        container = QWidget()
        container.setObjectName("ScrollContent")
        container.setMinimumWidth(0)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(28, 24, 28, 28)
        layout.setSpacing(18)

        # Header Row
        header_row = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        self.welcome_lbl = QLabel("Welcome back")
        self.welcome_lbl.setObjectName("PageTitle")
        self.account_sub_lbl = QLabel("Checking account status...")
        self.account_sub_lbl.setObjectName("PageSubtitle")
        title_col.addWidget(self.welcome_lbl)
        title_col.addWidget(self.account_sub_lbl)

        self.status_badge = StatusBadge("Connecting")
        header_row.addLayout(title_col)
        header_row.addStretch()
        header_row.addWidget(self.status_badge, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header_row)

        # Quick Actions Card
        actions_card = QFrame()
        actions_card.setObjectName("Card")
        actions_v = QVBoxLayout(actions_card)
        actions_v.setContentsMargins(18, 16, 18, 16)
        actions_v.setSpacing(12)

        self.state_detail_lbl = QLabel("Initializing synchronization...")
        self.state_detail_lbl.setObjectName("SecondaryLabel")
        self.state_detail_lbl.setWordWrap(True)
        actions_v.addWidget(self.state_detail_lbl)

        btn_row = FlowLayout(spacing=10)
        self.sync_now_btn = make_button(
            "Sync Now", "PrimaryBtn", icon_name="sync", icon_color="#FFFFFF",
            tooltip="Run bidirectional synchronization immediately",
        )
        self.pause_btn = make_button(
            "Pause Sync", "SecondaryBtn", icon_name="pause", icon_color="#475569",
            tooltip="Pause or resume local file watching and remote polling",
        )
        self.open_folder_btn = make_button(
            "Open Local Folder", "SecondaryBtn", icon_name="folder", icon_color="#475569",
            tooltip="Open your local VaultCloud sync folder in File Explorer",
        )
        self.open_web_btn = make_button(
            "Open Web Drive", "SecondaryBtn", icon_name="globe", icon_color="#475569",
            tooltip="Open VaultCloud web dashboard in your default browser",
        )
        self.change_folder_btn = make_button(
            "Change Sync Folder", "SecondaryBtn", icon_name="settings", icon_color="#475569",
            tooltip="Select a different local directory to synchronize",
        )

        self.sync_now_btn.clicked.connect(lambda: self.service.trigger_sync_now(is_startup=False))
        self.pause_btn.clicked.connect(self.service.toggle_pause)
        self.open_folder_btn.clicked.connect(self._on_open_folder)
        self.open_web_btn.clicked.connect(self._on_open_web)
        self.change_folder_btn.clicked.connect(self._on_change_folder)

        for b in (self.sync_now_btn, self.pause_btn, self.open_folder_btn, self.open_web_btn, self.change_folder_btn):
            btn_row.addWidget(b)
        actions_v.addLayout(btn_row)
        layout.addWidget(actions_card)

        # KPI Cards Grid
        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(14)
        self.card_uploaded = StatCard("Uploaded (Session)", "upload", accent="#2563EB")
        self.card_downloaded = StatCard("Downloaded (Session)", "download", accent="#0284C7")
        self.card_tracked = StatCard("Tracked Files", "files", accent="#16A34A")
        self.card_storage = StatCard("Cloud Storage", "hard_drive", accent="#7C3AED")

        kpi_grid.addWidget(self.card_uploaded, 0, 0)
        kpi_grid.addWidget(self.card_downloaded, 0, 1)
        kpi_grid.addWidget(self.card_tracked, 0, 2)
        kpi_grid.addWidget(self.card_storage, 0, 3)
        for col in range(4):
            kpi_grid.setColumnStretch(col, 1)
        layout.addLayout(kpi_grid)

        # Sync Environment Info Card
        info_card = QFrame()
        info_card.setObjectName("Card")
        info_grid = QGridLayout(info_card)
        info_grid.setContentsMargins(18, 16, 18, 16)
        info_grid.setHorizontalSpacing(24)
        info_grid.setVerticalSpacing(10)

        info_title = QLabel("Synchronization Details")
        info_title.setObjectName("SectionTitle")
        info_grid.addWidget(info_title, 0, 0, 1, 2)

        self.lbl_last_sync = QLabel("Never")
        self.lbl_folder_path = QLabel("")
        self.lbl_folder_path.setWordWrap(True)
        self.lbl_backend = QLabel("")
        self.lbl_backend.setWordWrap(True)
        self.lbl_conflicts = QLabel("0")

        rows = [
            ("Last successful sync", self.lbl_last_sync),
            ("Local sync folder", self.lbl_folder_path),
            ("Backend server", self.lbl_backend),
            ("Active conflicts", self.lbl_conflicts),
        ]
        for idx, (cap, val_lbl) in enumerate(rows, start=1):
            c_lbl = QLabel(cap)
            c_lbl.setObjectName("MutedLabel")
            c_lbl.setMinimumWidth(160)
            val_lbl.setStyleSheet("font-weight: 500;")
            info_grid.addWidget(c_lbl, idx, 0, alignment=Qt.AlignmentFlag.AlignTop)
            info_grid.addWidget(val_lbl, idx, 1)

        info_grid.setColumnStretch(1, 1)
        layout.addWidget(info_card)

        # Recent Activity Card
        recent_card = QFrame()
        recent_card.setObjectName("Card")
        recent_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.recent_card = recent_card
        recent_v = QVBoxLayout(recent_card)
        recent_v.setContentsMargins(18, 16, 18, 16)
        recent_v.setSpacing(10)

        recent_hdr = QHBoxLayout()
        recent_title = QLabel("Recent Sync Activity")
        recent_title.setObjectName("SectionTitle")
        view_all_btn = QPushButton("View all activity →")
        view_all_btn.setObjectName("LinkBtn")
        view_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        view_all_btn.clicked.connect(lambda: self.navigate_requested.emit("activity"))
        recent_hdr.addWidget(recent_title)
        recent_hdr.addStretch()
        recent_hdr.addWidget(view_all_btn)
        recent_v.addLayout(recent_hdr)

        self.recent_list_layout = QVBoxLayout()
        self.recent_list_layout.setSpacing(6)
        recent_v.addLayout(self.recent_list_layout)
        layout.addWidget(recent_card)

        layout.addStretch()
        scroll.setWidget(container)
        outer.addWidget(scroll)

    def refresh(self, snap: SyncSnapshot, activities: list[ActivityEntry]) -> None:
        if snap.email:
            name_part = snap.email.split("@")[0]
            self.welcome_lbl.setText(f"Welcome back, {name_part}")
            self.account_sub_lbl.setText(f"Signed in as {snap.email}")
        else:
            self.welcome_lbl.setText("VaultCloud Dashboard")
            self.account_sub_lbl.setText("Not signed in")

        self.status_badge.set_state(snap.state)
        self.state_detail_lbl.setText(snap.state_detail or snap.state)

        self.sync_now_btn.setEnabled(not snap.is_syncing and snap.state != "Authentication Required")
        self.sync_now_btn.setText("Syncing..." if snap.is_syncing else "Sync Now")
        if snap.is_paused:
            self.pause_btn.setText("Resume Sync")
            from app.ui.icons import svg_icon
            self.pause_btn.setIcon(svg_icon("play", color="#16A34A", size=16))
        else:
            self.pause_btn.setText("Pause Sync")
            from app.ui.icons import svg_icon
            self.pause_btn.setIcon(svg_icon("pause", color="#475569", size=16))

        self.card_uploaded.set_data(str(snap.uploaded_count), "Files uploaded this session")
        self.card_downloaded.set_data(str(snap.downloaded_count), "Files downloaded this session")
        self.card_tracked.set_data(str(snap.tracked_count), "Synced items in local index")

        if snap.storage_used_bytes is not None and snap.storage_quota_bytes:
            pct = snap.storage_percentage if snap.storage_percentage is not None else (
                snap.storage_used_bytes / snap.storage_quota_bytes * 100.0
            )
            self.card_storage.set_data(
                f"{pct:.1f}%",
                f"{format_bytes(snap.storage_used_bytes)} of {format_bytes(snap.storage_quota_bytes)}",
            )
        else:
            self.card_storage.set_data("—", "Available when connected to backend")

        self.lbl_last_sync.setText(format_timestamp(snap.last_sync_time))
        self.lbl_folder_path.setText(snap.sync_folder)
        self.lbl_folder_path.setToolTip(snap.sync_folder)
        self.lbl_backend.setText(snap.backend_url)
        if snap.conflict_count > 0:
            self.lbl_conflicts.setText(f"{snap.conflict_count} conflict(s) require review")
            self.lbl_conflicts.setStyleSheet("color: #DC2626; font-weight: 600;")
        else:
            self.lbl_conflicts.setText("None")
            self.lbl_conflicts.setStyleSheet("color: #16A34A; font-weight: 500;")

        # Rebuild recent activities cleanly without detaching widgets into top-level windows
        self.recent_card.setUpdatesEnabled(False)
        try:
            while self.recent_list_layout.count():
                child = self.recent_list_layout.takeAt(0)
                w = child.widget()
                if w is not None:
                    w.hide()
                    w.deleteLater()

            if not activities:
                empty_lbl = QLabel(
                    "No synchronization events recorded in this session yet.",
                    self.recent_card,
                )
                empty_lbl.setObjectName("MutedLabel")
                self.recent_list_layout.addWidget(empty_lbl)
            else:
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
                for entry in activities[:4]:
                    row_frame = QFrame(self.recent_card)
                    row_frame.setObjectName("SubtleCard")
                    row_frame.setFixedHeight(38)
                    r_lay = QHBoxLayout(row_frame)
                    r_lay.setContentsMargins(12, 0, 12, 0)
                    r_lay.setSpacing(10)
                    ic_name, ic_color = icon_map.get(entry.kind, ("activity", "#64748B"))
                    ic_lbl = QLabel(row_frame)
                    ic_lbl.setPixmap(svg_pixmap(ic_name, color=ic_color, size=15))

                    title_lbl = QLabel(entry.title, row_frame)
                    title_lbl.setStyleSheet("font-weight: 600; font-size: 12.5px;")

                    det_text = entry.detail or ""
                    if len(det_text) > 58:
                        det_text = det_text[:55] + "..."
                    det_lbl = QLabel(det_text, row_frame)
                    det_lbl.setObjectName("MutedLabel")

                    time_lbl = QLabel(entry.timestamp, row_frame)
                    time_lbl.setObjectName("MutedLabel")

                    r_lay.addWidget(ic_lbl)
                    r_lay.addWidget(title_lbl)
                    r_lay.addWidget(det_lbl, stretch=1)
                    r_lay.addWidget(time_lbl)
                    self.recent_list_layout.addWidget(row_frame)
        finally:
            self.recent_card.setUpdatesEnabled(True)

        self.recent_card.updateGeometry()

    def _on_open_folder(self) -> None:
        ok, err = self.service.open_sync_folder()
        if not ok:
            QMessageBox.warning(self, "Open Folder", err)

    def _on_open_web(self) -> None:
        ok, err = self.service.open_web_drive()
        if not ok:
            QMessageBox.warning(self, "Open Web Drive", err)

    def _on_change_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Select Local VaultCloud Sync Folder", self.service.get_sync_folder()
        )
        if chosen:
            ok, msg = self.service.change_sync_folder(chosen)
            if not ok:
                QMessageBox.warning(self, "Change Sync Folder", msg)
