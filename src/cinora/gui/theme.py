"""Design system: rich colour tokens for light/dark and one shared Qt stylesheet."""
from __future__ import annotations

from pathlib import Path
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

_ASSETS_DIR = Path(__file__).resolve().parent / "assets"

LIGHT = {
    "bg": "#F2F5FC",
    "bg_elevated": "#F8FAFF",
    "surface": "#FFFFFF",
    "surface_hover": "#F7F9FE",
    "border": "#DCE3F2",
    "border_strong": "#C4D0EA",
    "divider": "#E8EEF8",
    "text": "#162038",
    "text_secondary": "#3E4B69",
    "muted": "#667391",
    "primary": "#416FCB",
    "primary_hover": "#3560B8",
    "primary_pressed": "#2A509E",
    "primary_soft": "#E9EFFB",
    "soft": "#8FA9E8",
    "lavender": "#B7A6EA",
    "track": "#E4EAF7",
    "disabled": "#D2DAEE",
    "sidebar": "#233B78",
    "sidebar_border": "#2E498F",
    "sidebar_text": "#E7EEFF",
    "sidebar_muted": "#9DB2E6",
    "sidebar_hover": "#304D97",
    "nav_active": "#4A74D1",
    "alt_row": "#F7F9FE",
    "row_hover": "#EDF2FC",
    "success": "#17805F",
    "success_bg": "#E3F6EF",
    "warning": "#B36812",
    "warning_bg": "#FDF2E2",
    "danger": "#C03B4E",
    "danger_bg": "#FCE8EC",
    "info": "#335FB8",
    "info_bg": "#E8EFFC",
    "shimmer_base": "#E7ECF7",
    "shimmer_highlight": "#F6F8FE",
    "shadow": "#1B2F66",
}

DARK = {
    "bg": "#0F1526",
    "bg_elevated": "#141C32",
    "surface": "#19213A",
    "surface_hover": "#202A49",
    "border": "#273253",
    "border_strong": "#364572",
    "divider": "#222C4A",
    "text": "#EBF0FC",
    "text_secondary": "#C2CCE6",
    "muted": "#8F9CBC",
    "primary": "#6F96F0",
    "primary_hover": "#86A8F6",
    "primary_pressed": "#5981DF",
    "primary_soft": "#223059",
    "soft": "#8FA9E8",
    "lavender": "#B7A6EA",
    "track": "#253052",
    "disabled": "#26304E",
    "sidebar": "#0A0F1D",
    "sidebar_border": "#19223B",
    "sidebar_text": "#DFE7FF",
    "sidebar_muted": "#8392BA",
    "sidebar_hover": "#161F38",
    "nav_active": "#3C66C4",
    "alt_row": "#1C2540",
    "row_hover": "#242F52",
    "success": "#3FC79B",
    "success_bg": "#15322B",
    "warning": "#F0A84A",
    "warning_bg": "#352817",
    "danger": "#F06E80",
    "danger_bg": "#381D26",
    "info": "#83A8F7",
    "info_bg": "#1D2C52",
    "shimmer_base": "#202A47",
    "shimmer_highlight": "#2D3B63",
    "shadow": "#000000",
}

THEMES = {"light": LIGHT, "dark": DARK}
THEME_MODES = ("auto", "light", "dark")

CATEGORY_ICONS = {
    "Documents": "📄", "Spreadsheets": "📊", "Presentations": "📽️", "Images": "🖼️",
    "Videos": "🎬", "Audio": "🎵", "Archives": "🗜️", "Installers": "💿",
    "Mobile packages": "📱", "Code": "💻", "Others": "📦",
}


def category_icon(name: str) -> str:
    """Legacy emoji icon helper (UI now renders crisp SVG icons via icons.py)."""
    return CATEGORY_ICONS.get(name, "📁")


def resolve_theme(mode: str, app: QApplication | None = None) -> str:
    """Resolve ``mode`` ('auto', 'light', 'dark') to 'light' or 'dark'."""
    if mode in THEMES:
        return mode
    instance = app or QApplication.instance()
    if isinstance(instance, QApplication):
        scheme = instance.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            return "dark"
    return "light"


def tokens_for(mode: str, app: QApplication | None = None) -> dict[str, str]:
    """Return the active colour token dictionary for ``mode``."""
    return THEMES[resolve_theme(mode, app)]


_STYLE = Template("""
QWidget {
    color: $text;
    font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
    font-size: 9.5pt;
}
QMainWindow, QDialog, QWidget#Content, QWidget#TabBody {
    background: $bg;
}
QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget {
    background: transparent;
    border: none;
}
QLabel { background: transparent; }
QLabel#PageTitle {
    font-family: "Segoe UI Variable Display", "Segoe UI", sans-serif;
    font-size: 20pt;
    font-weight: 700;
    color: $text;
}
QLabel#CardTitle {
    font-size: 11.5pt;
    font-weight: 600;
    color: $text;
}
QLabel#Muted { color: $muted; }
QLabel#Secondary { color: $text_secondary; }
QLabel#StatTitle {
    color: $muted;
    font-size: 9pt;
    font-weight: 600;
}
QLabel#StatValue {
    font-family: "Segoe UI Variable Display", "Segoe UI", sans-serif;
    font-size: 22pt;
    font-weight: 700;
    color: $text;
}
QLabel#FolderChip {
    background: $surface;
    border: 1px solid $border;
    border-radius: 7px;
    padding: 3px 10px;
    color: $text_secondary;
    font-size: 8.8pt;
}
QLabel#Banner {
    background: $surface;
    border: 1px solid $lavender;
    border-radius: 10px;
    padding: 10px 14px;
}
QLabel#EmptyState { color: $muted; padding: 28px 16px; }

QFrame#Sidebar {
    background: $sidebar;
    border-right: 1px solid $sidebar_border;
}
QFrame#Sidebar QLabel { color: $sidebar_text; }
QLabel#AppName {
    font-family: "Segoe UI Variable Display", "Segoe UI", sans-serif;
    font-size: 18pt;
    font-weight: 700;
    color: #FFFFFF;
}
QLabel#Tagline { color: $sidebar_muted; font-size: 8.5pt; }
QLabel#VersionTag { color: $sidebar_muted; font-size: 8pt; }
QPushButton#NavButton {
    text-align: left;
    padding: 9px 14px;
    border: none;
    border-radius: 10px;
    background: transparent;
    color: $sidebar_text;
    font-weight: 500;
    outline: none;
}
QPushButton#NavButton:hover {
    background: $sidebar_hover;
    color: #FFFFFF;
}
QPushButton#NavButton:checked {
    background: transparent;
    color: #FFFFFF;
    font-weight: 700;
}
QPushButton#SidebarFooterBtn {
    text-align: left;
    padding: 8px 12px;
    border: 1px solid $sidebar_border;
    border-radius: 9px;
    background: $sidebar_hover;
    color: $sidebar_text;
    font-size: 8.8pt;
    font-weight: 600;
    outline: none;
}
QPushButton#SidebarFooterBtn:hover {
    border-color: $soft;
    color: #FFFFFF;
}

QPushButton {
    background: $primary;
    color: #FFFFFF;
    border: 1px solid $primary;
    border-radius: 8px;
    padding: 7px 16px;
    font-weight: 600;
    outline: none;
}
QPushButton:hover {
    background: $primary_hover;
    border-color: $primary_hover;
}
QPushButton:pressed {
    background: $primary_pressed;
    border-color: $primary_pressed;
}
QPushButton:disabled {
    background: $disabled;
    border-color: $disabled;
    color: $muted;
}
QPushButton#Secondary {
    background: $surface;
    color: $text;
    border: 1px solid $border;
}
QPushButton#Secondary:hover {
    background: $surface_hover;
    border-color: $border_strong;
}
QPushButton#Secondary:pressed { background: $track; }
QPushButton#Secondary:disabled {
    background: $track;
    border-color: $border;
    color: $muted;
}
QPushButton#CompactSecondary {
    background: $surface;
    color: $text;
    border: 1px solid $border;
    border-radius: 7px;
    padding: 4px 10px;
    font-size: 8.8pt;
    font-weight: 600;
}
QPushButton#CompactSecondary:hover {
    background: $primary_soft;
    border-color: $primary;
    color: $primary;
}
QPushButton#CompactSecondary:disabled {
    background: $track;
    color: $muted;
    border-color: $border;
}
QPushButton#GhostBtn {
    background: transparent;
    color: $muted;
    border: none;
    border-radius: 6px;
    padding: 4px 8px;
    font-weight: 600;
}
QPushButton#GhostBtn:hover {
    background: $track;
    color: $text;
}
QPushButton#LinkBtn {
    background: transparent;
    color: $primary;
    border: none;
    border-radius: 6px;
    padding: 3px 6px;
    font-weight: 600;
}
QPushButton#LinkBtn:hover {
    background: $primary_soft;
}
QPushButton#SegmentBtn {
    background: $surface;
    color: $text_secondary;
    border: 1px solid $border;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
}
QPushButton#SegmentBtn:hover {
    background: $surface_hover;
    border-color: $border_strong;
    color: $text;
}
QPushButton#SegmentBtn:checked {
    background: $primary;
    color: #FFFFFF;
    border-color: $primary;
}
QPushButton#IconBtn {
    background: $surface;
    border: 1px solid $border;
    border-radius: 8px;
    padding: 5px;
    min-width: 28px;
    min-height: 28px;
}
QPushButton#IconBtn:hover {
    background: $primary_soft;
    border-color: $primary;
}

QProgressBar {
    background: $track;
    border: none;
    border-radius: 4px;
}
QProgressBar::chunk {
    background: $primary;
    border-radius: 4px;
}

QListWidget {
    background: transparent;
    border: none;
    outline: none;
}
QListWidget::item {
    padding: 6px 6px;
    border-bottom: 1px solid $divider;
    border-radius: 8px;
    margin-bottom: 2px;
}
QListWidget::item:hover {
    background: $row_hover;
}
QListWidget::item:selected {
    background: $primary_soft;
    color: $text;
    border-bottom: 1px solid transparent;
}

QTableWidget {
    background: $surface;
    alternate-background-color: $alt_row;
    border: 1px solid $border;
    border-radius: 10px;
    selection-background-color: $primary_soft;
    selection-color: $text;
    outline: none;
}
QTableWidget::item {
    padding: 6px 10px;
    border-bottom: 1px solid $divider;
}
QTableWidget::item:hover {
    background: $row_hover;
}
QTableCornerButton::section {
    background: $bg_elevated;
    border: none;
    border-bottom: 1px solid $border;
}
QHeaderView::section {
    background: $bg_elevated;
    color: $muted;
    border: none;
    border-bottom: 1px solid $border;
    padding: 8px 10px;
    font-size: 8.6pt;
    font-weight: 700;
}

QCheckBox { spacing: 8px; background: transparent; outline: none; }
QCheckBox::indicator, QTableWidget::indicator {
    width: 16px;
    height: 16px;
    border: 1.5px solid $border_strong;
    border-radius: 4px;
    background: $surface;
}
QCheckBox::indicator:hover, QTableWidget::indicator:hover { border-color: $primary; }
QCheckBox::indicator:checked, QTableWidget::indicator:checked {
    background: $primary;
    border-color: $primary;
    image: url($check_icon);
}
QCheckBox::indicator:disabled, QTableWidget::indicator:disabled {
    background: $track;
    border-color: $disabled;
}

QLineEdit {
    background: $surface;
    color: $text;
    border: 1px solid $border;
    border-radius: 8px;
    padding: 6px 12px;
}
QLineEdit:hover { border-color: $border_strong; }
QLineEdit:focus { border-color: $primary; }

QComboBox {
    background: $surface;
    color: $text;
    border: 1px solid $border;
    border-radius: 8px;
    padding: 6px 28px 6px 12px;
    min-height: 22px;
    outline: none;
}
QComboBox:hover, QComboBox:focus { border-color: $primary; }
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 26px;
    border: none;
    background: transparent;
}
QComboBox::down-arrow { image: url($chevron_icon); width: 12px; height: 12px; }
QComboBox QAbstractItemView {
    background: $surface;
    color: $text;
    border: 1px solid $border;
    border-radius: 0px;
    selection-background-color: $primary_soft;
    selection-color: $text;
    outline: none;
    padding: 2px;
}
QComboBox QAbstractItemView::item { padding: 6px 10px; min-height: 24px; border: none; }
QComboBox QAbstractItemView::item:selected { background: $primary_soft; color: $text; }

QTabWidget::pane { border: none; background: transparent; margin-top: 8px; }
QTabBar::tab {
    background: transparent;
    color: $muted;
    border: none;
    border-bottom: 2px solid transparent;
    padding: 8px 18px;
    margin-right: 6px;
    font-weight: 600;
    outline: none;
}
QTabBar::tab:hover { color: $text; }
QTabBar::tab:selected { color: $primary; border-bottom: 2px solid $primary; }

QSplitter::handle { background: transparent; height: 10px; }

QScrollBar:vertical { background: transparent; width: 7px; margin: 2px 0; }
QScrollBar::handle:vertical { background: $border_strong; border-radius: 3px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: $soft; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 7px; margin: 0 2px; }
QScrollBar::handle:horizontal { background: $border_strong; border-radius: 3px; min-width: 30px; }
QScrollBar::handle:horizontal:hover { background: $soft; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

QToolTip {
    background: $surface;
    color: $text;
    border: 1px solid $border_strong;
    padding: 6px 10px;
    border-radius: 7px;
}
QMessageBox { background: $bg; }
""")


def build_stylesheet(theme: str) -> str:
    """Stylesheet text for effective ``theme`` ('light' or 'dark')."""
    tokens = dict(THEMES[theme])
    tokens["check_icon"] = (_ASSETS_DIR / "check.svg").as_posix()
    chevron = "chevron_dark.svg" if theme == "dark" else "chevron_light.svg"
    tokens["chevron_icon"] = (_ASSETS_DIR / chevron).as_posix()
    return _STYLE.substitute(tokens)


def apply_theme(app: QApplication, mode: str) -> str:
    """Apply ``mode`` ('auto', 'light', 'dark') and return effective theme name."""
    effective = resolve_theme(mode, app)
    app.setStyleSheet(build_stylesheet(effective))
    return effective
