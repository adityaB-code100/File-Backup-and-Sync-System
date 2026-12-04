"""
Theme definitions and QSS stylesheets for VaultCloud Desktop Sync Agent.
Provides Light (default) and Dark palettes inspired by modern cloud clients.
"""

from __future__ import annotations

LIGHT_PALETTE = {
    "name": "light",
    "bg_app": "#F8FAFC",
    "bg_sidebar": "#FFFFFF",
    "bg_card": "#FFFFFF",
    "bg_subtle": "#F1F5F9",
    "bg_hover": "#EFF6FF",
    "bg_nav_active": "#EFF6FF",
    "bg_input": "#FFFFFF",
    "border": "#E2E8F0",
    "border_focus": "#2563EB",
    "text_primary": "#0F172A",
    "text_secondary": "#475569",
    "text_muted": "#64748B",
    "accent": "#2563EB",
    "accent_hover": "#1D4ED8",
    "accent_text": "#FFFFFF",
    "danger": "#DC2626",
    "danger_bg": "#FEF2F2",
    "danger_border": "#FECACA",
    "success": "#16A34A",
    "success_bg": "#DCFCE7",
    "warning": "#D97706",
    "warning_bg": "#FEF3C7",
    "info_bg": "#DBEAFE",
    "info": "#1D4ED8",
    "table_alt": "#F8FAFC",
}

DARK_PALETTE = {
    "name": "dark",
    "bg_app": "#0B1120",
    "bg_sidebar": "#111827",
    "bg_card": "#111827",
    "bg_subtle": "#1E293B",
    "bg_hover": "#1E293B",
    "bg_nav_active": "#1E3A5F",
    "bg_input": "#0F172A",
    "border": "#1F2937",
    "border_focus": "#3B82F6",
    "text_primary": "#F8FAFC",
    "text_secondary": "#CBD5E1",
    "text_muted": "#94A3B8",
    "accent": "#3B82F6",
    "accent_hover": "#2563EB",
    "accent_text": "#FFFFFF",
    "danger": "#EF4444",
    "danger_bg": "#3B1518",
    "danger_border": "#7F1D1D",
    "success": "#22C55E",
    "success_bg": "#143321",
    "warning": "#F59E0B",
    "warning_bg": "#3A280A",
    "info_bg": "#172554",
    "info": "#60A5FA",
    "table_alt": "#0F172A",
}


def get_palette(theme_name: str) -> dict[str, str]:
    return DARK_PALETTE if theme_name == "dark" else LIGHT_PALETTE


def build_stylesheet(theme_name: str) -> str:
    p = get_palette(theme_name)
    return f"""
    QMainWindow, QWidget#RootWindow, QWidget#LoginRoot, QWidget#ScrollContent {{
        background-color: {p['bg_app']};
        color: {p['text_primary']};
        font-family: "Segoe UI", "Inter", system-ui, sans-serif;
        font-size: 13px;
    }}

    QScrollArea, QScrollArea > QWidget {{
        background-color: {p['bg_app']};
        border: none;
    }}

    QWidget#Sidebar {{
        background-color: {p['bg_sidebar']};
        border-right: 1px solid {p['border']};
    }}

    QFrame#Card, QFrame#LoginCard {{
        background-color: {p['bg_card']};
        border: 1px solid {p['border']};
        border-radius: 12px;
    }}

    QFrame#SubtleCard {{
        background-color: {p['bg_subtle']};
        border: 1px solid {p['border']};
        border-radius: 10px;
    }}

    QLabel {{
        color: {p['text_primary']};
        background: transparent;
    }}
    QLabel#PageTitle {{
        font-size: 21px;
        font-weight: 700;
        color: {p['text_primary']};
    }}
    QLabel#PageSubtitle {{
        font-size: 13px;
        color: {p['text_muted']};
    }}
    QLabel#SectionTitle {{
        font-size: 14px;
        font-weight: 600;
        color: {p['text_primary']};
    }}
    QLabel#MutedLabel {{
        color: {p['text_muted']};
        font-size: 12px;
    }}
    QLabel#SecondaryLabel {{
        color: {p['text_secondary']};
        font-size: 13px;
    }}
    QLabel#StatValue {{
        font-size: 22px;
        font-weight: 700;
        color: {p['text_primary']};
    }}

    /* Sidebar navigation buttons */
    QPushButton#NavButton {{
        text-align: left;
        padding: 10px 14px;
        border-radius: 8px;
        border: none;
        background-color: transparent;
        color: {p['text_secondary']};
        font-size: 13.5px;
        font-weight: 500;
    }}
    QPushButton#NavButton:hover {{
        background-color: {p['bg_hover']};
        color: {p['text_primary']};
    }}
    QPushButton#NavButton[active="true"] {{
        background-color: {p['bg_nav_active']};
        color: {p['accent']};
        font-weight: 600;
    }}

    /* Standard & Variant Action Buttons */
    QPushButton#PrimaryBtn {{
        background-color: {p['accent']};
        color: {p['accent_text']};
        border: none;
        border-radius: 8px;
        padding: 9px 16px;
        font-weight: 600;
        font-size: 13px;
    }}
    QPushButton#PrimaryBtn:hover {{
        background-color: {p['accent_hover']};
    }}
    QPushButton#PrimaryBtn:disabled {{
        opacity: 0.55;
        background-color: {p['border']};
        color: {p['text_muted']};
    }}

    QPushButton#SecondaryBtn {{
        background-color: {p['bg_card']};
        color: {p['text_primary']};
        border: 1px solid {p['border']};
        border-radius: 8px;
        padding: 8px 14px;
        font-weight: 500;
        font-size: 13px;
    }}
    QPushButton#SecondaryBtn:hover {{
        background-color: {p['bg_subtle']};
        border-color: {p['text_muted']};
    }}
    QPushButton#SecondaryBtn:disabled {{
        color: {p['text_muted']};
    }}

    QPushButton#DangerBtn {{
        background-color: {p['danger_bg']};
        color: {p['danger']};
        border: 1px solid {p['danger_border']};
        border-radius: 8px;
        padding: 8px 14px;
        font-weight: 600;
        font-size: 13px;
    }}
    QPushButton#DangerBtn:hover {{
        background-color: {p['danger']};
        color: #FFFFFF;
    }}

    QPushButton#LinkBtn {{
        background: transparent;
        border: none;
        color: {p['accent']};
        font-weight: 600;
        font-size: 12.5px;
        padding: 2px 4px;
    }}
    QPushButton#LinkBtn:hover {{
        text-decoration: underline;
    }}

    /* Inputs & Comboboxes */
    QLineEdit, QComboBox {{
        background-color: {p['bg_input']};
        color: {p['text_primary']};
        border: 1px solid {p['border']};
        border-radius: 8px;
        padding: 9px 12px;
        font-size: 13px;
    }}
    QLineEdit:focus, QComboBox:focus {{
        border: 1.5px solid {p['border_focus']};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {p['bg_card']};
        color: {p['text_primary']};
        border: 1px solid {p['border']};
        selection-background-color: {p['bg_nav_active']};
        selection-color: {p['accent']};
    }}

    QCheckBox {{
        color: {p['text_secondary']};
        spacing: 8px;
        font-size: 13px;
    }}
    QCheckBox::indicator {{
        width: 17px;
        height: 17px;
        border-radius: 4px;
        border: 1.5px solid {p['border']};
        background: {p['bg_input']};
    }}
    QCheckBox::indicator:checked {{
        background: {p['accent']};
        border-color: {p['accent']};
    }}

    /* Tables */
    QTableWidget {{
        background-color: {p['bg_card']};
        alternate-background-color: {p['table_alt']};
        color: {p['text_primary']};
        border: 1px solid {p['border']};
        border-radius: 10px;
        gridline-color: transparent;
        selection-background-color: {p['bg_nav_active']};
        selection-color: {p['text_primary']};
    }}
    QTableWidget::item {{
        padding: 8px 10px;
        border-bottom: 1px solid {p['border']};
    }}
    QHeaderView::section {{
        background-color: {p['bg_subtle']};
        color: {p['text_secondary']};
        font-weight: 600;
        font-size: 12px;
        padding: 9px 10px;
        border: none;
        border-bottom: 1px solid {p['border']};
    }}

    /* Progress Bar */
    QProgressBar {{
        background-color: {p['bg_subtle']};
        border: none;
        border-radius: 4px;
        height: 8px;
        text-align: center;
    }}
    QProgressBar::chunk {{
        background-color: {p['accent']};
        border-radius: 4px;
    }}

    /* Scroll Area & Scrollbars */
    QScrollArea {{
        border: none;
        background: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {p['border']};
        border-radius: 4px;
        min-height: 28px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {p['text_muted']};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    """
