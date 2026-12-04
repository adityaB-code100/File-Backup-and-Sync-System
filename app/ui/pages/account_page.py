"""
Account Page — Displays logged-in email, account status, backend connection, storage, and logout.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.service import DesktopSyncService, SyncSnapshot
from app.ui.widgets import StatusBadge, format_bytes, make_button


class AccountPage(QWidget):
    logout_requested = Signal()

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

        title = QLabel("Account")
        title.setObjectName("PageTitle")
        sub = QLabel("Your active VaultCloud identity and connection summary")
        sub.setObjectName("PageSubtitle")
        layout.addWidget(title)
        layout.addWidget(sub)

        # Profile Card
        card = QFrame()
        card.setObjectName("Card")
        cv = QVBoxLayout(card)
        cv.setContentsMargins(22, 20, 22, 20)
        cv.setSpacing(14)

        top = QHBoxLayout()
        top.setSpacing(14)

        self.avatar_lbl = QLabel("VC")
        self.avatar_lbl.setFixedSize(52, 52)
        self.avatar_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.avatar_lbl.setStyleSheet(
            "background-color: #2563EB; color: #FFFFFF; font-size: 18px; font-weight: 700; border-radius: 26px;"
        )

        info_col = QVBoxLayout()
        info_col.setSpacing(4)
        self.email_lbl = QLabel("Not signed in")
        self.email_lbl.setStyleSheet("font-size: 16px; font-weight: 700;")
        self.acct_status_lbl = QLabel("Account status: —")
        self.acct_status_lbl.setObjectName("MutedLabel")
        info_col.addWidget(self.email_lbl)
        info_col.addWidget(self.acct_status_lbl)

        self.conn_badge = StatusBadge("Connecting")

        top.addWidget(self.avatar_lbl)
        top.addLayout(info_col, stretch=1)
        top.addWidget(self.conn_badge, alignment=Qt.AlignmentFlag.AlignTop)
        cv.addLayout(top)

        self.backend_lbl = QLabel("")
        self.backend_lbl.setObjectName("SecondaryLabel")
        self.backend_lbl.setWordWrap(True)
        cv.addWidget(self.backend_lbl)

        # Storage Bar
        self.storage_lbl = QLabel("Storage usage: —")
        self.storage_lbl.setStyleSheet("font-weight: 600;")
        self.storage_bar = QProgressBar()
        self.storage_bar.setRange(0, 100)
        self.storage_bar.setValue(0)
        self.storage_bar.setTextVisible(False)
        cv.addWidget(self.storage_lbl)
        cv.addWidget(self.storage_bar)

        btn_row = QHBoxLayout()
        self.web_btn = make_button("Open Web Drive", "SecondaryBtn", icon_name="globe", icon_color="#475569")
        self.logout_btn = make_button("Sign Out", "DangerBtn", icon_name="logout", icon_color="#DC2626")
        self.web_btn.clicked.connect(self._open_web)
        self.logout_btn.clicked.connect(self.logout_requested.emit)
        btn_row.addWidget(self.web_btn)
        btn_row.addStretch()
        btn_row.addWidget(self.logout_btn)
        cv.addSpacing(4)
        cv.addLayout(btn_row)

        layout.addWidget(card)
        layout.addStretch()

        scroll.setWidget(container)
        outer.addWidget(scroll)

    def refresh(self, snap: SyncSnapshot) -> None:
        if snap.email:
            self.email_lbl.setText(snap.email)
            initials = snap.email[:2].upper()
            self.avatar_lbl.setText(initials)
            self.acct_status_lbl.setText(f"Account status: Active  •  User ID: {snap.user_id}")
        else:
            self.email_lbl.setText("Not signed in")
            self.avatar_lbl.setText("VC")
            self.acct_status_lbl.setText("Account status: Authentication Required")

        self.conn_badge.set_state(snap.state)
        self.backend_lbl.setText(f"Backend server: {snap.backend_url}   •   {snap.state_detail}")

        if snap.storage_used_bytes is not None and snap.storage_quota_bytes:
            pct = snap.storage_percentage if snap.storage_percentage is not None else (
                snap.storage_used_bytes / snap.storage_quota_bytes * 100.0
            )
            self.storage_lbl.setText(
                f"Cloud storage: {format_bytes(snap.storage_used_bytes)} used of "
                f"{format_bytes(snap.storage_quota_bytes)} ({pct:.1f}%)"
            )
            self.storage_bar.setValue(min(100, max(0, int(round(pct)))))
        else:
            self.storage_lbl.setText("Cloud storage: Unavailable while offline")
            self.storage_bar.setValue(0)

    def _open_web(self) -> None:
        ok, err = self.service.open_web_drive()
        if not ok:
            QMessageBox.warning(self, "Open Web Drive", err)
