"""Design system: colour tokens for light/dark and one shared Qt stylesheet."""
from __future__ import annotations

from pathlib import Path
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

_ASSETS_DIR = Path(__file__).resolve().parent / "assets"

LIGHT = {
    "bg": "#F0F4FC", "surface": "#FFFFFF", "border": "#D9E1F2", "text": "#1B2540",
    "muted": "#66708A", "primary": "#416FCB", "primary_hover": "#3560B5",
    "soft": "#8FA9E8", "lavender": "#B7A6EA", "track": "#E3E9F7",
    "disabled": "#C9D3EC", "sidebar": "#2F4F9A", "sidebar_text": "#EAF0FF",
    "sidebar_muted": "#B9C8F0", "sidebar_hover": "#3E62B8", "nav_active": "#5B86E6",
    "alt_row": "#F6F8FD",
}
DARK = {
    "bg": "#12172A", "surface": "#1B2238", "border": "#2B3555", "text": "#E8EDFB",
    "muted": "#98A2C3", "primary": "#6F95EE", "primary_hover": "#86A8F5",
    "soft": "#8FA9E8", "lavender": "#B7A6EA", "track": "#2B3555",
    "disabled": "#2B3555", "sidebar": "#0D1224", "sidebar_text": "#DCE5FF",
    "sidebar_muted": "#8F9BC4", "sidebar_hover": "#1B2442", "nav_active": "#416FCB",
    "alt_row": "#1F2741",
}
THEMES = {"light": LIGHT, "dark": DARK}
THEME_MODES = ("auto", "light", "dark")

CATEGORY_ICONS = {
    "Documents": "📄", "Spreadsheets": "📊", "Presentations": "📽️", "Images": "🖼️",
    "Videos": "🎬", "Audio": "🎵", "Archives": "🗜️", "Installers": "💿",
    "Mobile packages": "📱", "Code": "💻", "Others": "📦",
}


def category_icon(name: str) -> str:
    """Emoji icon for a category (generic folder for custom ones)."""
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


_STYLE = Template("""
QWidget { color: $text; font-family: "Segoe UI", sans-serif; font-size: 10pt; }
QMainWindow, QDialog, QWidget#Content, QWidget#TabBody { background: $bg; }
QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget { background: $bg; border: none; }
QLabel { background: transparent; }
QLabel#PageTitle { font-size: 20pt; font-weight: 700; }
QLabel#CardTitle { font-size: 12pt; font-weight: 600; }
QLabel#Muted, QLabel#StatTitle { color: $muted; }
QLabel#StatTitle { font-size: 9pt; }
QLabel#StatValue { font-size: 22pt; font-weight: 700; color: $primary; }
QLabel#Banner { background: $surface; border: 1px solid $lavender; border-radius: 8px; padding: 10px 14px; }
QLabel#EmptyState { color: $muted; padding: 28px 16px; }

QFrame#Card { background: $surface; border: 1px solid $border; border-radius: 12px; }

QFrame#Sidebar { background: $sidebar; }
QFrame#Sidebar QLabel { color: $sidebar_text; }
QLabel#AppName { font-size: 22pt; font-weight: 700; color: #FFFFFF; }
QLabel#Tagline { color: $sidebar_muted; font-size: 9pt; }
QPushButton#NavButton { text-align: left; padding: 10px 14px; border: none; border-radius: 10px;
    background: transparent; color: $sidebar_text; font-weight: 500; outline: none; }
QPushButton#NavButton:hover { background: $sidebar_hover; }
QPushButton#NavButton:checked { background: $nav_active; color: #FFFFFF; font-weight: 700; }

QPushButton { background: $primary; color: #FFFFFF; border: none; border-radius: 8px;
    padding: 8px 18px; font-weight: 600; outline: none; }
QPushButton:hover { background: $primary_hover; }
QPushButton:disabled { background: $disabled; color: $muted; }
QPushButton#Secondary { background: $surface; color: $text; border: 1px solid $border; }
QPushButton#Secondary:hover { background: $track; }
QPushButton#Secondary:disabled { background: $track; color: $muted; }
QPushButton#CompactSecondary { background: $surface; color: $text; border: 1px solid $border;
    border-radius: 6px; padding: 4px 12px; font-weight: 600; }
QPushButton#CompactSecondary:hover { background: $track; }
QPushButton#SegmentBtn { background: $surface; color: $text; border: 1px solid $border;
    border-radius: 8px; padding: 7px 16px; font-weight: 600; }
QPushButton#SegmentBtn:hover { background: $track; }
QPushButton#SegmentBtn:checked { background: $primary; color: #FFFFFF; border-color: $primary; }

QProgressBar { background: $track; border: none; border-radius: 4px; }
QProgressBar::chunk { background: $primary; border-radius: 4px; }

QListWidget { background: transparent; border: none; outline: none; }
QListWidget::item { padding: 8px 6px; border-bottom: 1px solid $border; }
QListWidget::item:selected { background: $track; color: $text; border-radius: 6px; }

QTableWidget { background: $surface; alternate-background-color: $alt_row; border: 1px solid $border;
    border-radius: 8px; selection-background-color: $track; selection-color: $text; outline: none; }
QTableWidget::item { padding: 6px 10px; border-bottom: 1px solid $border; }
QTableCornerButton::section { background: $bg; border: none; border-bottom: 1px solid $border; }
QHeaderView::section { background: $bg; color: $muted; border: none; border-bottom: 1px solid $border;
    padding: 8px 10px; font-weight: 600; }

QCheckBox { spacing: 8px; background: transparent; outline: none; }
QCheckBox::indicator, QTableWidget::indicator {
    width: 16px; height: 16px; border: 1.5px solid $border; border-radius: 4px; background: $surface; }
QCheckBox::indicator:hover, QTableWidget::indicator:hover { border-color: $primary; }
QCheckBox::indicator:checked, QTableWidget::indicator:checked {
    background: $primary; border-color: $primary; image: url($check_icon); }
QCheckBox::indicator:disabled, QTableWidget::indicator:disabled {
    background: $track; border-color: $disabled; }

QLineEdit { background: $surface; color: $text; border: 1px solid $border;
    border-radius: 8px; padding: 7px 12px; }
QLineEdit:focus { border-color: $primary; }

QComboBox { background: $surface; color: $text; border: 1px solid $border;
    border-radius: 8px; padding: 6px 28px 6px 12px; min-height: 22px; outline: none; }
QComboBox:hover, QComboBox:focus { border-color: $primary; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right;
    width: 26px; border: none; background: transparent; }
QComboBox::down-arrow { image: url($chevron_icon); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: $surface; color: $text; border: 1px solid $border;
    border-radius: 0px; selection-background-color: $track; selection-color: $text;
    outline: none; padding: 2px; }
QComboBox QAbstractItemView::item { padding: 6px 10px; min-height: 24px; border: none; }
QComboBox QAbstractItemView::item:selected { background: $track; color: $text; }

QTabWidget::pane { border: none; background: transparent; margin-top: 10px; }
QTabBar::tab { background: transparent; color: $muted; border: none; border-bottom: 2px solid transparent;
    padding: 8px 18px; margin-right: 6px; font-weight: 600; outline: none; }
QTabBar::tab:hover { color: $text; }
QTabBar::tab:selected { color: $primary; border-bottom: 2px solid $primary; }

QSplitter::handle { background: transparent; height: 8px; }

QScrollBar:vertical { background: transparent; width: 8px; margin: 2px 0; }
QScrollBar::handle:vertical { background: $soft; border-radius: 4px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 8px; margin: 0 2px; }
QScrollBar::handle:horizontal { background: $soft; border-radius: 4px; min-width: 30px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QToolTip { background: $surface; color: $text; border: 1px solid $border; padding: 6px 8px; border-radius: 6px; }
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
