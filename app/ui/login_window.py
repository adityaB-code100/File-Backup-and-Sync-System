"""
Polished Login Screen for the VaultCloud Desktop Sync Agent.
"""

from __future__ import annotations

import threading
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import config
from app.service import DesktopSyncService
from app.ui.icons import create_brand_pixmap, svg_icon


class _LoginSignals(QObject):
    finished = Signal(bool, str)
    forgot_error = Signal(str)


class LoginView(QWidget):
    """Centered modern card login interface with show/hide password and async auth."""

    login_succeeded = Signal()

    def __init__(self, service: DesktopSyncService, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("LoginRoot")
        self.service = service
        self._signals = _LoginSignals()
        self._signals.finished.connect(self._on_login_finished)
        self._signals.forgot_error.connect(self._on_forgot_error)
        self._password_visible = False

        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.setContentsMargins(24, 24, 24, 24)

        card = QFrame()
        card.setObjectName("LoginCard")
        card.setFixedWidth(430)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(32, 32, 32, 28)
        layout.setSpacing(14)

        # Brand Header
        logo_lbl = QLabel()
        logo_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_lbl.setPixmap(create_brand_pixmap(48))

        title_lbl = QLabel("Sign in to VaultCloud")
        title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_lbl.setStyleSheet("font-size: 20px; font-weight: 700;")

        sub_lbl = QLabel("Sync your local folder securely with CloudSyncVault")
        sub_lbl.setObjectName("MutedLabel")
        sub_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(logo_lbl)
        layout.addWidget(title_lbl)
        layout.addWidget(sub_lbl)
        layout.addSpacing(6)

        # Error Banner
        self.error_banner = QFrame()
        self.error_banner.setVisible(False)
        self.error_banner.setStyleSheet(
            "QFrame { background-color: #FEF2F2; border: 1px solid #FECACA; border-radius: 8px; }"
        )
        err_layout = QHBoxLayout(self.error_banner)
        err_layout.setContentsMargins(12, 8, 12, 8)
        self.error_lbl = QLabel("")
        self.error_lbl.setWordWrap(True)
        self.error_lbl.setStyleSheet("color: #B91C1C; font-size: 12.5px; font-weight: 500; background: transparent;")
        err_layout.addWidget(self.error_lbl)
        layout.addWidget(self.error_banner)

        # Email Field
        email_lbl = QLabel("Email address")
        email_lbl.setStyleSheet("font-weight: 600; font-size: 12.5px;")
        self.email_input = QLineEdit()
        self.email_input.setPlaceholderText("you@example.com")
        saved_email = self.service.get_saved_email()
        if saved_email:
            self.email_input.setText(saved_email)
        layout.addWidget(email_lbl)
        layout.addWidget(self.email_input)

        # Password Field + Show/Hide Toggle
        pwd_lbl = QLabel("Password")
        pwd_lbl.setStyleSheet("font-weight: 600; font-size: 12.5px;")
        layout.addWidget(pwd_lbl)

        pwd_row = QHBoxLayout()
        pwd_row.setSpacing(6)
        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Enter your password")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)

        self.eye_btn = QPushButton()
        self.eye_btn.setObjectName("SecondaryBtn")
        self.eye_btn.setFixedSize(38, 38)
        self.eye_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.eye_btn.setToolTip("Show / hide password")
        self.eye_btn.setIcon(svg_icon("eye", color="#64748B", size=17))
        self.eye_btn.clicked.connect(self._toggle_password_visibility)

        pwd_row.addWidget(self.password_input)
        pwd_row.addWidget(self.eye_btn)
        layout.addLayout(pwd_row)

        # Remember me + Forgot Password row
        options_row = QHBoxLayout()
        self.remember_chk = QCheckBox("Remember me")
        self.remember_chk.setChecked(self.service.get_remember_login())
        self.remember_chk.setToolTip("Stores session tokens and password securely in Windows Credential Manager")

        self.forgot_btn = QPushButton("Forgot Password?")
        self.forgot_btn.setObjectName("LinkBtn")
        self.forgot_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.forgot_btn.setToolTip("Open VaultCloud password reset page in your web browser")
        self.forgot_btn.clicked.connect(self._on_forgot_password)

        options_row.addWidget(self.remember_chk)
        options_row.addStretch()
        options_row.addWidget(self.forgot_btn)
        layout.addLayout(options_row)

        # Primary Login Button
        self.login_btn = QPushButton("Sign In")
        self.login_btn.setObjectName("PrimaryBtn")
        self.login_btn.setFixedHeight(40)
        self.login_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.login_btn.clicked.connect(self._submit_login)
        layout.addWidget(self.login_btn)

        # Backend URL indicator
        self.backend_lbl = QLabel(f"Server: {config.get_backend_url()}")
        self.backend_lbl.setObjectName("MutedLabel")
        self.backend_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.backend_lbl.setWordWrap(True)
        layout.addSpacing(4)
        layout.addWidget(self.backend_lbl)

        self.email_input.returnPressed.connect(self._submit_login)
        self.password_input.returnPressed.connect(self._submit_login)

        outer.addWidget(card)

    def refresh_backend_label(self) -> None:
        self.backend_lbl.setText(f"Server: {config.get_backend_url()}")

    def _toggle_password_visibility(self) -> None:
        self._password_visible = not self._password_visible
        if self._password_visible:
            self.password_input.setEchoMode(QLineEdit.EchoMode.Normal)
            self.eye_btn.setIcon(svg_icon("eye_off", color="#2563EB", size=17))
        else:
            self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
            self.eye_btn.setIcon(svg_icon("eye", color="#64748B", size=17))

    def _set_loading(self, loading: bool) -> None:
        self.login_btn.setEnabled(not loading)
        self.email_input.setEnabled(not loading)
        self.password_input.setEnabled(not loading)
        self.remember_chk.setEnabled(not loading)
        self.login_btn.setText("Signing in..." if loading else "Sign In")

    def _show_error(self, message: str) -> None:
        self.error_lbl.setText(message)
        self.error_banner.setVisible(bool(message))

    def _submit_login(self) -> None:
        email = self.email_input.text().strip()
        password = self.password_input.text()
        if not email or not password:
            self._show_error("Please enter both your email address and password.")
            return

        self._show_error("")
        self._set_loading(True)
        remember = self.remember_chk.isChecked()

        def _worker():
            ok, msg = self.service.login(email, password, remember=remember)
            self._signals.finished.emit(ok, msg)

        threading.Thread(target=_worker, daemon=True, name="VaultCloudLoginWorker").start()

    def _on_login_finished(self, ok: bool, msg: str) -> None:
        self._set_loading(False)
        if ok:
            self.password_input.clear()
            self._show_error("")
            self.login_succeeded.emit()
        else:
            self._show_error(msg or "Sign in failed. Please check your credentials.")

    def _on_forgot_password(self) -> None:
        self.service.open_forgot_password(
            on_error=lambda err: self._signals.forgot_error.emit(err)
        )

    def _on_forgot_error(self, msg: str) -> None:
        QMessageBox.warning(self, "Forgot Password", msg)
