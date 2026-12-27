"""Cinora v2.1 UI Design Tokens & QSS Stylesheet (Light & Dark).

Replicates the AI Studio redesign with single-elevation hairline surfaces,
calm unboxed status labels, tabular numeric styling, and explicit padding
rules that prevent Qt vertical clipping.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

_ASSETS_DIR = Path(__file__).resolve().parent / "assets"


@dataclass(frozen=True)
class ThemePalette:
    name: str
    is_dark: bool
    # Canvas & surfaces (60-30-10 discipline)
    canvas: str
    surface: str
    surface_subtle: str
    surface_hover: str
    surface_selected: str
    # Borders & dividers
    border: str
    border_subtle: str
    border_strong: str
    # Sidebar (calm deep slate-indigo)
    sidebar_bg: str
    sidebar_border: str
    sidebar_text: str
    sidebar_text_active: str
    sidebar_muted: str
    sidebar_active_bg: str
    sidebar_hover_bg: str
    sidebar_indicator: str
    # Typography
    text_primary: str
    text_secondary: str
    text_muted: str
    # Brand accent (10% budget)
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_soft: str
    accent_text: str
    # Semantic (paired with text/icon labels, never color-only)
    success: str
    success_soft: str
    warning: str
    warning_soft: str
    danger: str
    danger_soft: str
    # Controls
    toggle_track_off: str
    scrollbar_thumb: str
    scrollbar_hover: str


LIGHT_PALETTE = ThemePalette(
    name="light",
    is_dark=False,
    canvas="#F5F7FA",
    surface="#FFFFFF",
    surface_subtle="#FAFBFD",
    surface_hover="#F8FAFC",
    surface_selected="#EDF2FC",
    border="#E4E9F2",
    border_subtle="#EDF1F7",
    border_strong="#D8E0EB",
    sidebar_bg="#162038",
    sidebar_border="#1E2B46",
    sidebar_text="#9FB0C9",
    sidebar_text_active="#FFFFFF",
    sidebar_muted="#64748B",
    sidebar_active_bg="rgba(255, 255, 255, 28)",
    sidebar_hover_bg="rgba(255, 255, 255, 14)",
    sidebar_indicator="#7DA0F7",
    text_primary="#111827",
    text_secondary="#475569",
    text_muted="#64748B",
    accent="#3B66D4",
    accent_hover="#3158BA",
    accent_pressed="#284A9E",
    accent_soft="#EDF2FC",
    accent_text="#FFFFFF",
    success="#0F766E",
    success_soft="#E6F5F3",
    warning="#B45309",
    warning_soft="#FEF3C7",
    danger="#B91C1C",
    danger_soft="#FEE2E2",
    toggle_track_off="#CBD5E1",
    scrollbar_thumb="rgba(100, 116, 139, 64)",
    scrollbar_hover="rgba(100, 116, 139, 115)",
)

DARK_PALETTE = ThemePalette(
    name="dark",
    is_dark=True,
    canvas="#0B0F1A",
    surface="#131929",
    surface_subtle="#0F1524",
    surface_hover="#182135",
    surface_selected="#1B2845",
    border="#1E293B",
    border_subtle="#1C2538",
    border_strong="#2B3750",
    sidebar_bg="#0D1322",
    sidebar_border="#1E293B",
    sidebar_text="#94A3B8",
    sidebar_text_active="#F8FAFC",
    sidebar_muted="#64748B",
    sidebar_active_bg="rgba(125, 160, 247, 34)",
    sidebar_hover_bg="rgba(255, 255, 255, 12)",
    sidebar_indicator="#7DA0F7",
    text_primary="#F1F5F9",
    text_secondary="#CBD5E1",
    text_muted="#94A3B8",
    accent="#5B82F0",
    accent_hover="#4B72DF",
    accent_pressed="#3B62CE",
    accent_soft="#1B2845",
    accent_text="#FFFFFF",
    success="#5EEAD4",
    success_soft="#112F2C",
    warning="#FBBF24",
    warning_soft="#3A2506",
    danger="#FCA5A5",
    danger_soft="#3F1515",
    toggle_track_off="#334155",
    scrollbar_thumb="rgba(148, 163, 184, 56)",
    scrollbar_hover="rgba(148, 163, 184, 102)",
)

THEMES = {"light": LIGHT_PALETTE, "dark": DARK_PALETTE}
THEME_MODES = ("auto", "light", "dark")

# Harmonized categorical bar colors (muted, high contrast, zero neon rainbow)
CATEGORY_COLORS_LIGHT: Dict[str, str] = {
    "documents": "#3B66D4",
    "spreadsheets": "#0D9488",
    "presentations": "#D97706",
    "images": "#5B5BD6",
    "videos": "#D4486A",
    "audio": "#7C3AED",
    "archives": "#64748B",
    "installers": "#0284C7",
    "mobile packages": "#059669",
    "code": "#2563EB",
    "others": "#94A3B8",
}

CATEGORY_COLORS_DARK: Dict[str, str] = {
    "documents": "#5B82F0",
    "spreadsheets": "#2DD4BF",
    "presentations": "#F59E0B",
    "images": "#7C7EEB",
    "videos": "#F43F5E",
    "audio": "#A78BFA",
    "archives": "#94A3B8",
    "installers": "#38BDF8",
    "mobile packages": "#34D399",
    "code": "#60A5FA",
    "others": "#64748B",
}

# Shared spacing & motion constants
RADIUS_CARD = 12
RADIUS_CONTROL = 8
RADIUS_NAV = 10
SPACE_PAGE_X = 28
SPACE_PAGE_Y = 24
SPACE_SECTION = 20
ANIM_FAST_MS = 160
ANIM_NORMAL_MS = 220
ANIM_CHART_MS = 460
ANIM_COUNT_MS = 400
SIDEBAR_EXPANDED_W = 228
SIDEBAR_COMPACT_W = 72
RESPONSIVE_BREAKPOINT_W = 980


def get_palette(theme: str) -> ThemePalette:
    return DARK_PALETTE if theme == "dark" else LIGHT_PALETTE


def get_category_color(category_name: str, is_dark: bool) -> str:
    table = CATEGORY_COLORS_DARK if is_dark else CATEGORY_COLORS_LIGHT
    return table.get(category_name.strip().lower(), "#64748B" if not is_dark else "#94A3B8")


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


def build_stylesheet(p: ThemePalette | str, assets_dir: str = "") -> str:
    """Build complete QSS stylesheet using absolute/forward-slash asset paths."""
    palette = get_palette(p) if isinstance(p, str) else p
    base_assets = assets_dir or str(_ASSETS_DIR)
    chevron_name = "chevron_down_dark.svg" if palette.is_dark else "chevron_down.svg"
    chevron = f"{base_assets}/{chevron_name}".replace("\\", "/")
    check = f"{base_assets}/check.svg".replace("\\", "/")
    seg_track = "#0C1220" if palette.is_dark else "#EEF2F7"
    seg_checked_bg = "#22304D" if palette.is_dark else "#FFFFFF"
    seg_checked_border = "#3B5280" if palette.is_dark else "#D8E0EB"
    seg_checked_text = "#F8FAFC" if palette.is_dark else "#111827"

    return f"""
/* ---------- Base ---------- */
QMainWindow, QDialog, QWidget#MainShell {{
    background-color: {palette.canvas};
    color: {palette.text_primary};
    font-family: "Segoe UI Variable Text", "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}}

QScrollArea {{
    background: transparent;
    border: none;
}}

QScrollArea > QWidget > QWidget {{
    background: transparent;
}}

QLabel {{
    color: {palette.text_primary};
    background: transparent;
    border: none;
}}

QLabel#PageTitle {{
    font-family: "Segoe UI Variable Display", "Segoe UI", sans-serif;
    font-size: 24px;
    font-weight: 700;
    color: {palette.text_primary};
}}

QLabel#PageSubtitle {{
    font-size: 13px;
    color: {palette.text_muted};
}}

QLabel#SectionTitle {{
    font-size: 15px;
    font-weight: 600;
    color: {palette.text_primary};
}}

QLabel#CardTitle {{
    font-size: 14px;
    font-weight: 600;
    color: {palette.text_primary};
}}

QLabel#MutedText {{
    font-size: 12px;
    color: {palette.text_muted};
}}

QLabel#MonoText {{
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    color: {palette.text_secondary};
}}

/* ---------- Folder Path Chip ---------- */
QPushButton#FolderChip {{
    background-color: {palette.surface};
    color: {palette.text_secondary};
    border: 1px solid {palette.border};
    border-radius: 8px;
    padding: 5px 10px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    text-align: left;
}}
QPushButton#FolderChip:hover {{
    background-color: {palette.surface_hover};
    border-color: {palette.border_strong};
}}

/* ---------- Buttons ---------- */
QPushButton {{
    border-radius: {RADIUS_CONTROL}px;
    padding: 7px 14px;
    font-size: 13px;
    font-weight: 600;
    min-height: 20px;
    outline: none;
}}

QPushButton#PrimaryButton {{
    background-color: {palette.accent};
    color: {palette.accent_text};
    border: 1px solid {palette.accent};
}}
QPushButton#PrimaryButton:hover {{
    background-color: {palette.accent_hover};
    border-color: {palette.accent_hover};
}}
QPushButton#PrimaryButton:pressed {{
    background-color: {palette.accent_pressed};
}}
QPushButton#PrimaryButton:disabled {{
    background-color: {palette.surface_subtle};
    color: {palette.text_muted};
    border: 1px solid {palette.border};
}}

QPushButton#SecondaryButton {{
    background-color: {palette.surface};
    color: {palette.text_primary};
    border: 1px solid {palette.border_strong};
}}
QPushButton#SecondaryButton:hover {{
    background-color: {palette.surface_hover};
}}
QPushButton#SecondaryButton:disabled {{
    color: {palette.text_muted};
    border-color: {palette.border};
}}

QPushButton#GhostButton {{
    background-color: transparent;
    color: {palette.accent};
    border: none;
    padding: 4px 8px;
}}
QPushButton#GhostButton:hover {{
    background-color: {palette.accent_soft};
}}
QPushButton#GhostButton:disabled {{
    color: {palette.text_muted};
}}

QPushButton#GhostDangerButton {{
    background-color: transparent;
    color: {palette.warning};
    border: none;
    padding: 5px 10px;
}}
QPushButton#GhostDangerButton:hover {{
    background-color: {palette.warning_soft};
}}

QPushButton#IconButton {{
    background-color: transparent;
    color: {palette.text_muted};
    border: none;
    border-radius: 6px;
    padding: 5px;
    min-width: 28px;
    min-height: 28px;
}}
QPushButton#IconButton:hover {{
    background-color: {palette.surface_hover};
    color: {palette.text_primary};
}}
QPushButton#IconButton:disabled {{
    color: {palette.border_strong};
}}

QPushButton#TableActionButton {{
    background-color: {palette.surface};
    color: {palette.text_primary};
    border: 1px solid {palette.border_strong};
    border-radius: 7px;
    padding: 0px 12px;
    min-height: 28px;
    max-height: 28px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#TableActionButton:hover {{
    background-color: {palette.surface_hover};
    border-color: {palette.accent};
    color: {palette.accent};
}}
QPushButton#TableActionButton:pressed {{
    background-color: {palette.surface_selected};
}}
QPushButton#TableActionButton:disabled {{
    color: {palette.text_muted};
    border-color: {palette.border};
    background-color: {palette.surface_subtle};
}}

QPushButton#SidebarThemeButton {{
    background-color: rgba(255, 255, 255, 22);
    color: #E2E8F0;
    border: 1px solid rgba(255, 255, 255, 24);
    border-radius: 9px;
    padding: 0px 14px;
    min-height: 36px;
    max-height: 36px;
    font-size: 12.5px;
    font-weight: 500;
    text-align: center;
}}
QPushButton#SidebarThemeButton:hover {{
    background-color: rgba(255, 255, 255, 36);
    border-color: rgba(147, 180, 251, 90);
    color: #FFFFFF;
}}
QPushButton#SidebarThemeButton:pressed {{
    background-color: rgba(255, 255, 255, 48);
}}

/* ---------- Segmented Filter / Theme Buttons ---------- */
QFrame#SegmentGroup {{
    background-color: {seg_track};
    border: 1px solid {palette.border};
    border-radius: 9px;
    padding: 3px;
}}

QPushButton#SegmentButton {{
    background-color: transparent;
    color: {palette.text_muted};
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px 14px;
    min-height: 20px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton#SegmentButton:hover {{
    color: {palette.text_primary};
}}
QPushButton#SegmentButton:checked {{
    background-color: {seg_checked_bg};
    color: {seg_checked_text};
    border: 1px solid {seg_checked_border};
    font-weight: 600;
}}

/* ---------- Settings Underline Tabs ---------- */
QTabWidget::pane {{
    border: none;
    background: transparent;
    margin-top: 14px;
}}
QTabBar {{
    background: transparent;
    border-bottom: 1px solid {palette.border};
}}
QTabBar::tab {{
    background: transparent;
    color: {palette.text_muted};
    border: none;
    border-bottom: 2px solid transparent;
    padding: 8px 4px 10px 4px;
    margin-right: 24px;
    font-size: 13px;
    font-weight: 500;
    outline: none;
}}
QTabBar::tab:hover {{
    color: {palette.text_primary};
}}
QTabBar::tab:selected {{
    color: {palette.accent};
    border-bottom: 2px solid {palette.accent};
    font-weight: 600;
}}

/* ---------- Inputs & Combos ---------- */
QLineEdit, QComboBox {{
    background-color: {palette.surface};
    color: {palette.text_primary};
    border: 1px solid {palette.border_strong};
    border-radius: 8px;
    padding: 6px 10px;
    min-height: 22px;
    font-size: 13px;
    selection-background-color: {palette.accent};
    selection-color: #FFFFFF;
    outline: none;
}}
QLineEdit:focus, QComboBox:focus {{
    border: 1px solid {palette.accent};
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
    subcontrol-origin: padding;
    subcontrol-position: center right;
}}
QComboBox::down-arrow {{
    image: url("{chevron}");
    width: 12px;
    height: 12px;
}}
QComboBox QAbstractItemView {{
    background-color: {palette.surface};
    color: {palette.text_primary};
    border: 1px solid {palette.border_strong};
    border-radius: 0px;
    padding: 3px;
    selection-background-color: {palette.surface_selected};
    selection-color: {palette.text_primary};
    outline: none;
}}

/* ---------- Checkboxes ---------- */
QCheckBox {{
    spacing: 8px;
    color: {palette.text_primary};
    outline: none;
}}
QCheckBox::indicator, QTableWidget::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid {palette.border_strong};
    background-color: {palette.surface};
}}
QCheckBox::indicator:hover, QTableWidget::indicator:hover {{
    border-color: {palette.accent};
}}
QCheckBox::indicator:checked, QTableWidget::indicator:checked {{
    background-color: {palette.accent};
    border-color: {palette.accent};
    image: url("{check}");
}}
QCheckBox::indicator:disabled, QTableWidget::indicator:disabled {{
    background-color: {palette.surface_subtle};
    border-color: {palette.border};
}}

/* ---------- Tables (no cut-off cell borders) ---------- */
QTableWidget, QTableView {{
    background-color: {palette.surface};
    alternate-background-color: {palette.surface};
    color: {palette.text_primary};
    border: none;
    gridline-color: transparent;
    outline: none;
    selection-background-color: {palette.surface_selected};
    selection-color: {palette.text_primary};
}}
QTableWidget::item, QTableView::item {{
    padding: 8px 12px;
    border-bottom: 1px solid {palette.border_subtle};
    border-right: none;
    border-left: none;
}}
QTableWidget::item:selected, QTableView::item:selected {{
    background-color: {palette.surface_selected};
    color: {palette.text_primary};
    border-bottom: 1px solid {palette.border_subtle};
    border-right: none;
    border-left: none;
}}
QTableCornerButton::section {{
    background-color: {palette.surface_subtle};
    border: none;
    border-bottom: 1px solid {palette.border};
}}
QHeaderView::section {{
    background-color: {palette.surface_subtle};
    color: {palette.text_muted};
    font-size: 11px;
    font-weight: 600;
    padding: 9px 12px;
    border: none;
    border-bottom: 1px solid {palette.border};
    text-align: left;
}}

QSplitter::handle {{
    background: transparent;
    border: none;
}}

/* ---------- Scrollbars ---------- */
QScrollBar:vertical {{
    background: transparent;
    width: 9px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {palette.scrollbar_thumb};
    min-height: 28px;
    border-radius: 4px;
}}
QScrollBar::handle:vertical:hover {{
    background: {palette.scrollbar_hover};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 9px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {palette.scrollbar_thumb};
    min-width: 28px;
    border-radius: 4px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {palette.scrollbar_hover};
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}

QToolTip {{
    background-color: {palette.surface};
    color: {palette.text_primary};
    border: 1px solid {palette.border_strong};
    padding: 6px 10px;
    border-radius: 7px;
}}
QMessageBox {{
    background-color: {palette.surface};
    color: {palette.text_primary};
}}
"""


def apply_theme(app: QApplication, mode: str) -> str:
    """Apply ``mode`` ('auto', 'light', 'dark') and return effective theme name."""
    effective = resolve_theme(mode, app)
    app.setStyleSheet(build_stylesheet(get_palette(effective)))
    return effective
