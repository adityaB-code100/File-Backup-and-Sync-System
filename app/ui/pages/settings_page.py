"""
Settings Page — Sync folder, auto-sync, Windows startup, theme, backend details, and logout.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.service import (
    APP_VERSION,
    DesktopSyncService,
    SyncSnapshot,
    is_startup_enabled,
    is_startup_supported,
    set_startup_enabled,
)
from app.ui.widgets import make_button


class SettingsPage(QWidget):
    theme_changed = Signal(str)
    logout_requested = Signal()

    def __init__(self, service: DesktopSyncService, parent: QWidget | None = None):
        super().__init__(parent)
        self.service = service
        self._updating_ui = False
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

        title = QLabel("Settings")
        title.setObjectName("PageTitle")
        sub = QLabel("Configure your local synchronization folder, startup preferences, and appearance")
        sub.setObjectName("PageSubtitle")
        sub.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(sub)

        # Card 1: Synchronization
        sync_card = QFrame()
        sync_card.setObjectName("Card")
        sv = QVBoxLayout(sync_card)
        sv.setContentsMargins(20, 18, 20, 18)
        sv.setSpacing(14)

        s_hdr = QLabel("Synchronization")
        s_hdr.setObjectName("SectionTitle")
        sv.addWidget(s_hdr)

        folder_row = QHBoxLayout()
        f_col = QVBoxLayout()
        f_col.setSpacing(2)
        f_lbl = QLabel("Local sync folder")
        f_lbl.setStyleSheet("font-weight: 600;")
        self.folder_val_lbl = QLabel(self.service.get_sync_folder())
        self.folder_val_lbl.setObjectName("MutedLabel")
        self.folder_val_lbl.setWordWrap(True)
        f_col.addWidget(f_lbl)
        f_col.addWidget(self.folder_val_lbl)

        self.change_folder_btn = make_button("Change Folder...", "SecondaryBtn", icon_name="folder", icon_color="#475569")
        self.change_folder_btn.clicked.connect(self._on_change_folder)
        folder_row.addLayout(f_col, stretch=1)
        folder_row.addWidget(self.change_folder_btn)
        sv.addLayout(folder_row)

        self.auto_sync_chk = QCheckBox("Start synchronization automatically when VaultCloud opens")
        self.auto_sync_chk.setChecked(self.service.get_auto_sync())
        self.auto_sync_chk.toggled.connect(self._on_auto_sync_toggled)
        sv.addWidget(self.auto_sync_chk)

        pause_row = QHBoxLayout()
        p_lbl = QLabel("Pause or resume active file synchronization")
        p_lbl.setObjectName("SecondaryLabel")
        self.pause_btn = make_button("Pause Synchronization", "SecondaryBtn", icon_name="pause", icon_color="#475569")
        self.pause_btn.clicked.connect(self.service.toggle_pause)
        pause_row.addWidget(p_lbl, stretch=1)
        pause_row.addWidget(self.pause_btn)
        sv.addLayout(pause_row)

        layout.addWidget(sync_card)

        # Card 2: Appearance & Startup
        app_card = QFrame()
        app_card.setObjectName("Card")
        av = QVBoxLayout(app_card)
        av.setContentsMargins(20, 18, 20, 18)
        av.setSpacing(14)

        a_hdr = QLabel("Desktop & Appearance")
        a_hdr.setObjectName("SectionTitle")
        av.addWidget(a_hdr)

        theme_row = QHBoxLayout()
        t_lbl = QLabel("Application theme")
        t_lbl.setStyleSheet("font-weight: 600;")
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["Light (Default)", "Dark"])
        self.theme_combo.setCurrentIndex(1 if self.service.get_theme() == "dark" else 0)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_selected)
        theme_row.addWidget(t_lbl, stretch=1)
        theme_row.addWidget(self.theme_combo)
        av.addLayout(theme_row)

        self.startup_chk = QCheckBox("Start VaultCloud automatically when Windows starts")
        if is_startup_supported():
            self.startup_chk.setChecked(is_startup_enabled())
            self.startup_chk.toggled.connect(self._on_startup_toggled)
        else:
            self.startup_chk.setEnabled(False)
            self.startup_chk.setText("Start automatically on system startup (Windows only)")
        av.addWidget(self.startup_chk)

        layout.addWidget(app_card)

        # Card 3: Connection & Application Info
        conn_card = QFrame()
        conn_card.setObjectName("Card")
        cv = QVBoxLayout(conn_card)
        cv.setContentsMargins(20, 18, 20, 18)
        cv.setSpacing(10)

        c_hdr = QLabel("Connection & Application Info")
        c_hdr.setObjectName("SectionTitle")
        cv.addWidget(c_hdr)

        self.backend_url_lbl = QLabel("")
        self.backend_url_lbl.setObjectName("SecondaryLabel")
        self.backend_url_lbl.setWordWrap(True)
        self.device_id_lbl = QLabel(f"Device ID: {self.service.device_id}")
        self.device_id_lbl.setObjectName("MutedLabel")
        version_lbl = QLabel(f"Application version: VaultCloud Desktop Agent v{APP_VERSION}")
        version_lbl.setObjectName("MutedLabel")
        sec_note = QLabel("Tokens and credentials are stored in OS keyring / local app session; secrets are never displayed.")
        sec_note.setObjectName("MutedLabel")
        sec_note.setWordWrap(True)

        cv.addWidget(self.backend_url_lbl)
        cv.addWidget(self.device_id_lbl)
        cv.addWidget(version_lbl)
        cv.addWidget(sec_note)

        logout_row = QHBoxLayout()
        logout_row.addStretch()
        self.logout_btn = make_button("Sign Out", "DangerBtn", icon_name="logout", icon_color="#DC2626")
        self.logout_btn.clicked.connect(self.logout_requested.emit)
        logout_row.addWidget(self.logout_btn)
        cv.addSpacing(4)
        cv.addLayout(logout_row)

        layout.addWidget(conn_card)
        layout.addStretch()

        scroll.setWidget(container)
        outer.addWidget(scroll)

    def refresh(self, snap: SyncSnapshot) -> None:
        self._updating_ui = True
        try:
            self.folder_val_lbl.setText(snap.sync_folder)
            self.backend_url_lbl.setText(f"Backend endpoint: {snap.backend_url}   ({snap.state})")
            self.pause_btn.setText("Resume Synchronization" if snap.is_paused else "Pause Synchronization")
            self.theme_combo.setCurrentIndex(1 if self.service.get_theme() == "dark" else 0)
        finally:
            self._updating_ui = False

    def _on_change_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Select Local VaultCloud Sync Folder", self.service.get_sync_folder()
        )
        if chosen:
            ok, msg = self.service.change_sync_folder(chosen)
            if not ok:
                QMessageBox.warning(self, "Change Sync Folder", msg)

    def _on_auto_sync_toggled(self, checked: bool) -> None:
        if not self._updating_ui:
            self.service.set_auto_sync(checked)

    def _on_theme_selected(self, idx: int) -> None:
        if self._updating_ui:
            return
        theme = "dark" if idx == 1 else "light"
        self.service.set_theme(theme)
        self.theme_changed.emit(theme)

    def _on_startup_toggled(self, checked: bool) -> None:
        if self._updating_ui:
            return
        ok, msg = set_startup_enabled(checked)
        if not ok:
            self._updating_ui = True
            self.startup_chk.setChecked(not checked)
            self._updating_ui = False
            QMessageBox.warning(self, "Windows Startup", msg)
