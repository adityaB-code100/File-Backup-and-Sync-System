"""
Main Desktop Window, Sidebar Navigation, System Tray, and App Entry Runner.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import weakref
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from app.service import (
    APP_VERSION,
    STATE_AUTH_REQUIRED,
    DesktopSyncService,
)
from app.ui.icons import create_brand_pixmap, create_tray_icon, svg_icon
from app.ui.login_window import LoginView
from app.ui.pages.account_page import AccountPage
from app.ui.pages.activity_page import ActivityPage
from app.ui.pages.conflicts_page import ConflictsPage
from app.ui.pages.dashboard_page import DashboardPage
from app.ui.pages.files_page import FilesPage
from app.ui.pages.settings_page import SettingsPage
from app.ui.theme import build_stylesheet, get_palette
from app.ui.widgets import StatusBadge

logger = logging.getLogger("vaultcloud.ui")
_ACTIVE_MAIN_WINDOW_REF: weakref.ref[VaultCloudMainWindow] | None = None


def get_active_main_window() -> VaultCloudMainWindow | None:
    """Returns the currently active VaultCloudMainWindow if one exists and is not shutting down."""
    if _ACTIVE_MAIN_WINDOW_REF is None:
        return None
    win = _ACTIVE_MAIN_WINDOW_REF()
    if win is None or getattr(win, "_shutting_down", False):
        return None
    return win


class _ServiceBridge(QObject):
    """Thread-safe Qt signal bridge from background sync threads to the GUI thread."""

    changed = Signal()
    shutdown_complete = Signal()


class VaultCloudMainWindow(QMainWindow):
    def __init__(self, service: DesktopSyncService, start_minimized: bool = False):
        global _ACTIVE_MAIN_WINDOW_REF
        super().__init__()
        self.service = service
        self._start_minimized = start_minimized
        self._force_exit = False
        self._shutting_down = False
        self._tray_hint_shown = False
        _ACTIVE_MAIN_WINDOW_REF = weakref.ref(self)
        logger.info("VaultCloudMainWindow initialized (single main window instance).")

        self.setWindowTitle("VaultCloud — Desktop Sync Agent")
        self.setMinimumSize(940, 640)
        self.resize(1120, 740)
        self.setWindowIcon(create_tray_icon("Connecting"))

        self._bridge = _ServiceBridge()
        self._bridge.changed.connect(self._on_service_changed, Qt.ConnectionType.QueuedConnection)
        self._bridge.shutdown_complete.connect(self._on_shutdown_complete, Qt.ConnectionType.QueuedConnection)

        self._build_ui()
        self._build_tray()
        self._apply_theme(self.service.get_theme())

        self.service.subscribe(self._emit_change)
        self.service.check_saved_session_async()

        # Lightweight periodic refresh for My Files timestamps/statuses when visible
        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(5000)
        self._ui_timer.timeout.connect(self._periodic_page_refresh)
        self._ui_timer.start()

    def _emit_change(self) -> None:
        if self._shutting_down:
            return
        self._bridge.changed.emit()

    def _build_ui(self) -> None:
        self._root_stack = QStackedWidget()
        self.setCentralWidget(self._root_stack)

        # Page 0: Login View
        self.login_view = LoginView(self.service)
        self.login_view.login_succeeded.connect(self._on_login_succeeded)
        self._root_stack.addWidget(self.login_view)

        # Page 1: Authenticated Workspace (Sidebar + Content Stack)
        self._workspace = QWidget()
        self._workspace.setObjectName("RootWindow")
        ws_layout = QHBoxLayout(self._workspace)
        ws_layout.setContentsMargins(0, 0, 0, 0)
        ws_layout.setSpacing(0)

        # Left Sidebar
        self._sidebar = QWidget()
        self._sidebar.setObjectName("Sidebar")
        self._sidebar.setFixedWidth(246)
        sb_layout = QVBoxLayout(self._sidebar)
        sb_layout.setContentsMargins(14, 18, 14, 16)
        sb_layout.setSpacing(6)

        # Brand Header
        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(create_brand_pixmap(32))
        brand_col = QVBoxLayout()
        brand_col.setSpacing(0)
        b_name = QLabel("VaultCloud")
        b_name.setStyleSheet("font-size: 15px; font-weight: 700;")
        b_ver = QLabel(f"Desktop Agent v{APP_VERSION}")
        b_ver.setObjectName("MutedLabel")
        brand_col.addWidget(b_name)
        brand_col.addWidget(b_ver)
        brand_row.addWidget(logo)
        brand_row.addLayout(brand_col)
        brand_row.addStretch()
        sb_layout.addLayout(brand_row)
        sb_layout.addSpacing(14)

        # Navigation Buttons
        self._nav_buttons: dict[str, QPushButton] = {}
        nav_items = [
            ("dashboard", "Dashboard", "dashboard"),
            ("files", "My Files", "files"),
            ("activity", "Sync Activity", "activity"),
            ("conflicts", "Conflicts", "conflicts"),
            ("settings", "Settings", "settings"),
            ("account", "Account", "account"),
        ]
        for key, label, icon_name in nav_items:
            btn = QPushButton(f"  {label}")
            btn.setObjectName("NavButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setProperty("nav_key", key)
            btn.setProperty("icon_name", icon_name)
            btn.clicked.connect(lambda _=False, k=key: self.navigate_to(k))
            sb_layout.addWidget(btn)
            self._nav_buttons[key] = btn

        sb_layout.addStretch()

        # Bottom Status Card inside Sidebar
        status_box = QFrame()
        status_box.setObjectName("SubtleCard")
        st_v = QVBoxLayout(status_box)
        st_v.setContentsMargins(12, 10, 12, 10)
        st_v.setSpacing(8)
        self.sidebar_badge = StatusBadge("Connecting")
        self.sidebar_pause_btn = QPushButton("Pause Sync")
        self.sidebar_pause_btn.setObjectName("SecondaryBtn")
        self.sidebar_pause_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sidebar_pause_btn.clicked.connect(self.service.toggle_pause)
        st_v.addWidget(self.sidebar_badge)
        st_v.addWidget(self.sidebar_pause_btn)
        sb_layout.addWidget(status_box)

        # Main Page Stack
        self._pages_stack = QStackedWidget()
        self.dashboard_page = DashboardPage(self.service)
        self.files_page = FilesPage(self.service)
        self.activity_page = ActivityPage(self.service)
        self.conflicts_page = ConflictsPage(self.service)
        self.settings_page = SettingsPage(self.service)
        self.account_page = AccountPage(self.service)

        self.dashboard_page.navigate_requested.connect(self.navigate_to)
        self.settings_page.theme_changed.connect(self._apply_theme)
        self.settings_page.logout_requested.connect(self._confirm_logout)
        self.account_page.logout_requested.connect(self._confirm_logout)

        self._page_map = {
            "dashboard": self.dashboard_page,
            "files": self.files_page,
            "activity": self.activity_page,
            "conflicts": self.conflicts_page,
            "settings": self.settings_page,
            "account": self.account_page,
        }
        for page_widget in self._page_map.values():
            self._pages_stack.addWidget(page_widget)

        ws_layout.addWidget(self._sidebar)
        ws_layout.addWidget(self._pages_stack, stretch=1)
        self._root_stack.addWidget(self._workspace)

        self._current_nav = "dashboard"
        self.navigate_to("dashboard")

    def _build_tray(self) -> None:
        self._tray: QSystemTrayIcon | None = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return

        self._tray = QSystemTrayIcon(create_tray_icon("Connecting"), self)
        self._tray.setToolTip("VaultCloud Desktop Sync Agent")

        menu = QMenu(self)
        self._tray_open_act = QAction("Open Dashboard", self)
        self._tray_open_act.triggered.connect(self._restore_dashboard)

        self._tray_sync_act = QAction("Sync Now", self)
        self._tray_sync_act.triggered.connect(lambda: self.service.trigger_sync_now(is_startup=False))

        self._tray_pause_act = QAction("Pause Sync", self)
        self._tray_pause_act.triggered.connect(self.service.toggle_pause)

        self._tray_exit_act = QAction("Exit VaultCloud", self)
        self._tray_exit_act.triggered.connect(self.exit_safely)

        menu.addAction(self._tray_open_act)
        menu.addAction(self._tray_sync_act)
        menu.addAction(self._tray_pause_act)
        menu.addSeparator()
        menu.addAction(self._tray_exit_act)

        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._restore_dashboard()

    def _restore_dashboard(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if self._root_stack.currentWidget() is self._workspace:
            self.navigate_to("dashboard")

    def _apply_theme(self, theme_name: str) -> None:
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(theme_name))
        self._refresh_nav_styles(theme_name)

    def _refresh_nav_styles(self, theme_name: str | None = None) -> None:
        p = get_palette(theme_name or self.service.get_theme())
        for key, btn in self._nav_buttons.items():
            active = key == self._current_nav
            btn.setProperty("active", "true" if active else "false")
            icon_color = p["accent"] if active else p["text_secondary"]
            btn.setIcon(svg_icon(btn.property("icon_name"), color=icon_color, size=17))
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def navigate_to(self, key: str) -> None:
        if key not in self._page_map:
            return
        self._current_nav = key
        self._pages_stack.setCurrentWidget(self._page_map[key])
        self._refresh_nav_styles()
        self._refresh_current_page_data()

    def _refresh_current_page_data(self) -> None:
        snap = self.service.get_snapshot()
        activities = self.service.get_activities()
        if self._current_nav == "dashboard":
            self.dashboard_page.refresh(snap, activities)
        elif self._current_nav == "files":
            self.files_page.reload_files()
        elif self._current_nav == "activity":
            self.activity_page.refresh(activities)
        elif self._current_nav == "conflicts":
            self.conflicts_page.refresh()
        elif self._current_nav == "settings":
            self.settings_page.refresh(snap)
        elif self._current_nav == "account":
            self.account_page.refresh(snap)

    def _periodic_page_refresh(self) -> None:
        if self._shutting_down:
            return
        if self._root_stack.currentWidget() is self._workspace and self._current_nav == "files":
            self.files_page.reload_files()

    def _on_login_succeeded(self) -> None:
        self._root_stack.setCurrentWidget(self._workspace)
        self.navigate_to("dashboard")
        self._on_service_changed()

    def _on_service_changed(self) -> None:
        if self._shutting_down:
            return
        snap = self.service.get_snapshot()
        activities = self.service.get_activities()

        if snap.state == STATE_AUTH_REQUIRED:
            self.login_view.refresh_backend_label()
            self._root_stack.setCurrentWidget(self.login_view)
        elif snap.email:
            self._root_stack.setCurrentWidget(self._workspace)

        # Update sidebar badge & conflict counter
        self.sidebar_badge.set_state(snap.state)
        self.sidebar_pause_btn.setText("Resume Sync" if snap.is_paused else "Pause Sync")

        conflict_btn = self._nav_buttons["conflicts"]
        if snap.conflict_count > 0:
            conflict_btn.setText(f"  Conflicts ({snap.conflict_count})")
        else:
            conflict_btn.setText("  Conflicts")

        # Update tray
        tray_icon = create_tray_icon(snap.state)
        self.setWindowIcon(tray_icon)
        if self._tray is not None:
            self._tray.setIcon(tray_icon)
            self._tray.setToolTip(f"VaultCloud — {snap.state}\n{snap.email or 'Not signed in'}")
            self._tray_pause_act.setText("Resume Sync" if snap.is_paused else "Pause Sync")
            self._tray_sync_act.setEnabled(snap.state != STATE_AUTH_REQUIRED and not snap.is_syncing)

        # Update active page
        self.dashboard_page.refresh(snap, activities)
        if self._current_nav == "files":
            self.files_page.reload_files()
        elif self._current_nav == "activity":
            self.activity_page.refresh(activities)
        elif self._current_nav == "conflicts":
            self.conflicts_page.refresh()
        elif self._current_nav == "settings":
            self.settings_page.refresh(snap)
        elif self._current_nav == "account":
            self.account_page.refresh(snap)

    def _confirm_logout(self) -> None:
        reply = QMessageBox.question(
            self,
            "Sign Out",
            "Sign out of this VaultCloud account?\nYour local files will remain untouched.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            threading.Thread(target=self.service.logout, daemon=True, name="VaultCloudLogout").start()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._force_exit and not self._shutting_down and self._tray is not None and self._tray.isVisible():
            event.ignore()
            self.hide()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                self._tray.showMessage(
                    "VaultCloud is running in the background",
                    "Synchronization remains active. Right-click the tray icon to pause or exit.",
                    QSystemTrayIcon.MessageIcon.Information,
                    3000,
                )
            return

        if not self._shutting_down:
            self._force_exit = True
            self._shutting_down = True
            if self._ui_timer.isActive():
                self._ui_timer.stop()
            self.service.unsubscribe(self._emit_change)
            self.service.shutdown()
        elif self._ui_timer.isActive():
            self._ui_timer.stop()
        event.accept()

    def exit_safely(self) -> None:
        if self._shutting_down:
            return
        logger.info("Initiating controlled application exit.")
        self._shutting_down = True
        self._force_exit = True
        if self._ui_timer.isActive():
            self._ui_timer.stop()
        self.service.unsubscribe(self._emit_change)
        self.setEnabled(False)
        if self._tray is not None:
            self._tray.setToolTip("VaultCloud — Finishing active tasks and exiting...")

        def _do_shutdown():
            self.service.shutdown()
            self._bridge.shutdown_complete.emit()

        threading.Thread(target=_do_shutdown, daemon=True, name="VaultCloudShutdown").start()

    def _on_shutdown_complete(self) -> None:
        global _ACTIVE_MAIN_WINDOW_REF
        _ACTIVE_MAIN_WINDOW_REF = None
        if self._tray is not None:
            self._tray.hide()
        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()


def run_desktop_app(argv: list[str] | None = None) -> int:
    existing = get_active_main_window()
    if existing is not None:
        logger.info("Existing VaultCloudMainWindow detected; restoring existing window instead of creating another.")
        existing._restore_dashboard()
        return 0

    args = argv if argv is not None else sys.argv[1:]
    start_minimized = "--minimized" in args

    # High-DPI policy (Qt6 enables high DPI automatically; passThrough keeps scaling sharp)
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    qt_app = QApplication.instance() or QApplication(sys.argv)
    qt_app.setApplicationName("VaultCloud")
    qt_app.setQuitOnLastWindowClosed(False)

    service = DesktopSyncService()
    window = VaultCloudMainWindow(service, start_minimized=start_minimized)

    if start_minimized and QSystemTrayIcon.isSystemTrayAvailable():
        window.hide()
    else:
        window.show()

    return qt_app.exec()
