"""
Reusable polished UI widgets and formatting helpers for VaultCloud Desktop UI.
"""

from __future__ import annotations

from datetime import datetime
from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.ui.icons import svg_pixmap


class FlowLayout(QLayout):
    """Responsive wrapping layout for action button groups."""

    def __init__(self, parent: QWidget | None = None, margin: int = 0, spacing: int = 8):
        super().__init__(parent)
        self.setContentsMargins(margin, margin, margin, margin)
        self._spacing = spacing
        self._items = []

    def addItem(self, item) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        margins = self.contentsMargins()
        effective = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x = effective.x()
        y = effective.y()
        line_height = 0

        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + self._spacing
            if next_x - self._spacing > effective.right() and line_height > 0:
                x = effective.x()
                y = y + line_height + self._spacing
                next_x = x + hint.width() + self._spacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())

        return y + line_height - rect.y() + margins.bottom()


def format_bytes(size_bytes: int | None) -> str:
    if size_bytes is None:
        return "—"
    if size_bytes < 1024:
        return f"{size_bytes} B"
    for unit in ("KB", "MB", "GB", "TB"):
        size_bytes /= 1024.0
        if size_bytes < 1024.0:
            return f"{size_bytes:.1f} {unit}"
    return f"{size_bytes:.1f} PB"


def format_timestamp(raw: str | None) -> str:
    if not raw:
        return "Never"
    try:
        clean = raw.replace("Z", "+00:00")
        dt = datetime.fromisoformat(clean)
        if dt.tzinfo is not None:
            dt = dt.astimezone()
        return dt.strftime("%d %b %Y, %I:%M %p")
    except Exception:
        return str(raw)[:19].replace("T", " ")


_STATE_STYLES: dict[str, tuple[str, str, str]] = {
    # state -> (dot_hex, light_bg, light_fg)
    "Connected": ("#16A34A", "#DCFCE7", "#166534"),
    "Connecting": ("#2563EB", "#DBEAFE", "#1E40AF"),
    "Syncing": ("#2563EB", "#DBEAFE", "#1E40AF"),
    "Paused": ("#D97706", "#FEF3C7", "#92400E"),
    "Offline": ("#64748B", "#F1F5F9", "#334155"),
    "Authentication Required": ("#DC2626", "#FEE2E2", "#991B1B"),
    "Error": ("#DC2626", "#FEE2E2", "#991B1B"),
    "Synced": ("#16A34A", "#DCFCE7", "#166534"),
    "Pending Sync": ("#D97706", "#FEF3C7", "#92400E"),
    "Uploading": ("#2563EB", "#DBEAFE", "#1E40AF"),
    "Conflict": ("#DC2626", "#FEE2E2", "#991B1B"),
    "CloudDeleted": ("#64748B", "#F1F5F9", "#475569"),
    "Stopped": ("#64748B", "#F1F5F9", "#475569"),
}


class StatusBadge(QFrame):
    """Semantic pill badge displaying live state with a status indicator dot."""

    def __init__(self, text: str = "Connecting", parent: QWidget | None = None):
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(10, 4, 10, 4)
        self._layout.setSpacing(6)

        self._dot = QLabel()
        self._dot.setFixedSize(8, 8)
        self._label = QLabel(text)
        self._label.setStyleSheet("font-size: 12px; font-weight: 600;")

        self._layout.addWidget(self._dot)
        self._layout.addWidget(self._label)
        self.set_state(text)

    def set_state(self, state: str) -> None:
        dot, bg, fg = _STATE_STYLES.get(state, ("#64748B", "#F1F5F9", "#334155"))
        self.setStyleSheet(f"QFrame {{ background-color: {bg}; border-radius: 11px; border: none; }}")
        self._dot.setStyleSheet(f"background-color: {dot}; border-radius: 4px;")
        self._label.setText(state)
        self._label.setStyleSheet(f"color: {fg}; font-size: 12px; font-weight: 600; background: transparent;")


class StatCard(QFrame):
    """Rounded dashboard KPI metric card."""

    def __init__(self, title: str, icon_name: str, accent: str = "#2563EB", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("Card")
        self._accent = accent
        self._icon_name = icon_name

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        self._icon_lbl = QLabel()
        self._icon_lbl.setPixmap(svg_pixmap(icon_name, color=accent, size=18))
        self._title_lbl = QLabel(title)
        self._title_lbl.setObjectName("MutedLabel")
        self._title_lbl.setStyleSheet("font-size: 12.5px; font-weight: 600;")
        top.addWidget(self._icon_lbl)
        top.addWidget(self._title_lbl)
        top.addStretch()

        self.value_lbl = QLabel("0")
        self.value_lbl.setObjectName("StatValue")

        self.sub_lbl = QLabel("")
        self.sub_lbl.setObjectName("MutedLabel")
        self.sub_lbl.setWordWrap(True)

        layout.addLayout(top)
        layout.addWidget(self.value_lbl)
        layout.addWidget(self.sub_lbl)
        self.setMinimumWidth(0)

    def set_data(self, value: str, subtitle: str = "") -> None:
        self.value_lbl.setText(value)
        self.sub_lbl.setText(subtitle)


class EmptyState(QFrame):
    """Clean empty-state panel with vector icon, heading, and description."""

    def __init__(self, icon_name: str, title: str, subtitle: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("Card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 42, 32, 42)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(10)

        icon_lbl = QLabel()
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setPixmap(svg_pixmap(icon_name, color="#94A3B8", size=40))

        title_lbl = QLabel(title)
        title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_lbl.setStyleSheet("font-size: 15px; font-weight: 600;")

        sub_lbl = QLabel(subtitle)
        sub_lbl.setObjectName("MutedLabel")
        sub_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub_lbl.setWordWrap(True)
        sub_lbl.setMaximumWidth(420)

        layout.addWidget(icon_lbl)
        layout.addWidget(title_lbl)
        layout.addWidget(sub_lbl)


def make_button(
    text: str,
    object_name: str = "SecondaryBtn",
    icon_name: str | None = None,
    icon_color: str = "#475569",
    tooltip: str = "",
) -> QPushButton:
    btn = QPushButton(text)
    btn.setObjectName(object_name)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if icon_name:
        from app.ui.icons import svg_icon
        btn.setIcon(svg_icon(icon_name, color=icon_color, size=16))
    if tooltip:
        btn.setToolTip(tooltip)
    return btn
