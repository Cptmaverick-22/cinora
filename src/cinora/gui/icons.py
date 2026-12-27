"""Theme-aware vector SVG icon library with HiDPI pixmap caching."""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_SVG_WRAP = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
    'fill="none" stroke="{color}" stroke-width="1.85" '
    'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
)

_ICON_PATHS: dict[str, str] = {
    # Navigation
    "dashboard": (
        '<rect x="3" y="3" width="7" height="9" rx="2"/>'
        '<rect x="14" y="3" width="7" height="5" rx="2"/>'
        '<rect x="14" y="12" width="7" height="9" rx="2"/>'
        '<rect x="3" y="16" width="7" height="5" rx="2"/>'
    ),
    "organiser": (
        '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/>'
        '<path d="M12 11v4"/><path d="M10 13l2 2 2-2"/>'
    ),
    "duplicates": (
        '<rect x="9" y="9" width="11" height="11" rx="2"/>'
        '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>'
    ),
    "history": (
        '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/>'
        '<path d="M3 3v5h5"/>'
        '<path d="M12 7v5l3 2"/>'
    ),
    "settings": (
        '<circle cx="12" cy="12" r="3"/>'
        '<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06'
        'a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09'
        'A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83'
        'l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09'
        'A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83'
        'l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09'
        'a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83'
        'l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.604.852.997 1.51 1H21a2 2 0 1 1 0 4h-.09'
        'a1.65 1.65 0 0 0-1.51 1z"/>'
    ),
    # Theme
    "theme_auto": (
        '<rect x="2" y="3" width="20" height="14" rx="2"/>'
        '<path d="M8 21h8"/><path d="M12 17v4"/>'
    ),
    "sun": (
        '<circle cx="12" cy="12" r="4"/>'
        '<path d="M12 2v2"/><path d="M12 20v2"/>'
        '<path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/>'
        '<path d="M2 12h2"/><path d="M20 12h2"/>'
        '<path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>'
    ),
    "moon": '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
    # Categories
    "cat_documents": (
        '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>'
        '<path d="M14 2v6h6"/><path d="M8 13h8"/><path d="M8 17h5"/>'
    ),
    "cat_spreadsheets": (
        '<rect x="3" y="3" width="18" height="18" rx="2"/>'
        '<path d="M3 9h18"/><path d="M3 15h18"/><path d="M9 3v18"/>'
    ),
    "cat_presentations": (
        '<path d="M2 4h20"/><rect x="3" y="4" width="18" height="12" rx="2"/>'
        '<path d="M12 16v4"/><path d="m8 20 4-4 4 4"/>'
    ),
    "cat_images": (
        '<rect x="3" y="3" width="18" height="18" rx="2"/>'
        '<circle cx="9" cy="9" r="2"/><path d="m21 15-4.5-4.5L5 21"/>'
    ),
    "cat_videos": (
        '<rect x="2" y="5" width="15" height="14" rx="2"/>'
        '<path d="m17 9 5-3v12l-5-3z"/>'
    ),
    "cat_audio": (
        '<path d="M9 18V5l12-2v13"/>'
        '<circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>'
    ),
    "cat_archives": (
        '<rect x="3" y="4" width="18" height="4" rx="1"/>'
        '<path d="M5 8v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8"/>'
        '<path d="M10 12h4"/>'
    ),
    "cat_installers": (
        '<rect x="3" y="3" width="18" height="18" rx="2"/>'
        '<path d="M12 7v8"/><path d="m8.5 11.5 3.5 3.5 3.5-3.5"/><path d="M8 17h8"/>'
    ),
    "cat_mobile": (
        '<rect x="6" y="2" width="12" height="20" rx="2"/>'
        '<path d="M11 18h2"/>'
    ),
    "cat_code": (
        '<path d="m8 6-6 6 6 6"/><path d="m16 6 6 6-6 6"/><path d="m14 4-4 16"/>'
    ),
    "cat_others": (
        '<path d="M12 2 3 7l9 5 9-5-9-5z"/>'
        '<path d="m3 12 9 5 9-5"/><path d="m3 17 9 5 9-5"/>'
    ),
    "cat_custom": (
        '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/>'
    ),
    # Actions & status
    "folder": (
        '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/>'
    ),
    "folder_open": (
        '<path d="M6 14 4 19h15l2-7H7a2 2 0 0 0-1.9 1.4z"/>'
        '<path d="M3 18V7a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v3"/>'
    ),
    "refresh": (
        '<path d="M21 12a9 9 0 1 1-2.64-6.36L21 8"/>'
        '<path d="M21 3v5h-5"/>'
    ),
    "scan": (
        '<path d="M3 7V5a2 2 0 0 1 2-2h2"/><path d="M17 3h2a2 2 0 0 1 2 2v2"/>'
        '<path d="M21 17v2a2 2 0 0 1-2 2h-2"/><path d="M7 21H5a2 2 0 0 1-2-2v-2"/>'
        '<path d="M7 12h10"/>'
    ),
    "play": '<polygon points="6 4 20 12 6 20 6 4"/>',
    "pause": '<rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/>',
    "undo": '<path d="M3 7v6h6"/><path d="M21 17a9 9 0 0 0-9-9 9 9 0 0 0-6 2.3L3 13"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "check_circle": '<circle cx="12" cy="12" r="9"/><path d="m8.5 12.5 2.5 2.5 5-5.5"/>',
    "alert_triangle": (
        '<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/>'
        '<path d="M12 9v4"/><path d="M12 17h.01"/>'
    ),
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
    "x_circle": '<circle cx="12" cy="12" r="9"/><path d="m15 9-6 6"/><path d="m9 9 6 6"/>',
    "shield": (
        '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>'
        '<path d="m9 12 2 2 4-4"/>'
    ),
    "sparkles": (
        '<path d="m12 3 1.9 5.8a2 2 0 0 0 1.3 1.3L21 12l-5.8 1.9a2 2 0 0 0-1.3 1.3L12 21'
        'l-1.9-5.8a2 2 0 0 0-1.3-1.3L3 12l5.8-1.9a2 2 0 0 0 1.3-1.3L12 3z"/>'
    ),
    "plus": '<path d="M12 5v14"/><path d="M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "arrow_up": '<path d="m18 15-6-6-6 6"/>',
    "arrow_down": '<path d="m6 9 6 6 6-6"/>',
    "close": '<path d="m18 6-12 12"/><path d="m6 6 12 12"/>',
    "external": (
        '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>'
        '<path d="M15 3h6v6"/><path d="M10 14 21 3"/>'
    ),
    "file_text": (
        '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>'
        '<path d="M14 2v6h6"/><path d="M8 13h8"/><path d="M8 17h6"/>'
    ),
    "layers": (
        '<path d="m12 2 10 5-10 5L2 7l10-5z"/>'
        '<path d="m2 12 10 5 10-5"/><path d="m2 17 10 5 10-5"/>'
    ),
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "hard_drive": (
        '<path d="M22 12H2"/>'
        '<path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>'
        '<path d="M6 16h.01"/><path d="M10 16h.01"/>'
    ),
    "activity": '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
    "zap": '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
    "trash": (
        '<path d="M3 6h18"/><path d="M8 6V4h8v2"/>'
        '<path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/>'
    ),
    "sliders": (
        '<path d="M4 21v-7"/><path d="M4 10V3"/><path d="M12 21v-9"/>'
        '<path d="M12 8V3"/><path d="M20 21v-5"/><path d="M20 12V3"/>'
        '<path d="M1 14h6"/><path d="M9 8h6"/><path d="M17 16h6"/>'
    ),
    "bot": (
        '<rect x="3" y="8" width="18" height="12" rx="2"/>'
        '<path d="M12 2v6"/><path d="M9 14h.01"/><path d="M15 14h.01"/>'
    ),
    "user": (
        '<circle cx="12" cy="8" r="4"/>'
        '<path d="M5 20a7 7 0 0 1 14 0"/>'
    ),
}

CATEGORY_ICON_NAMES: dict[str, str] = {
    "Documents": "cat_documents",
    "Spreadsheets": "cat_spreadsheets",
    "Presentations": "cat_presentations",
    "Images": "cat_images",
    "Videos": "cat_videos",
    "Audio": "cat_audio",
    "Archives": "cat_archives",
    "Installers": "cat_installers",
    "Mobile packages": "cat_mobile",
    "Code": "cat_code",
    "Others": "cat_others",
}

CATEGORY_ACCENTS: dict[str, str] = {
    "Documents": "#416FCB",
    "Spreadsheets": "#1F9D7A",
    "Presentations": "#D97736",
    "Images": "#7C6AE6",
    "Videos": "#D95B7A",
    "Audio": "#9B6CE0",
    "Archives": "#6E82B5",
    "Installers": "#3B82B6",
    "Mobile packages": "#2A9D8F",
    "Code": "#5468D4",
    "Others": "#8FA9E8",
}

AVAILABLE_ICONS: frozenset[str] = frozenset(_ICON_PATHS)


def category_icon_name(category: str) -> str:
    """SVG icon key for a category name."""
    return CATEGORY_ICON_NAMES.get(category, "cat_custom")


def category_accent(category: str, fallback: str = "#416FCB") -> str:
    """Harmonious accent color hex for a category bar or badge."""
    return CATEGORY_ACCENTS.get(category, fallback)


def resource_path(rel: str) -> Path:
    """Resolve a bundled resource path in dev and PyInstaller frozen builds."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
    return base / rel


@lru_cache(maxsize=256)
def _render_svg_bytes(name: str, color: str, px: int) -> QPixmap:
    body = _ICON_PATHS.get(name, _ICON_PATHS["cat_custom"])
    svg = _SVG_WRAP.format(color=color, body=body).encode("utf-8")
    renderer = QSvgRenderer(QByteArray(svg))
    pixmap = QPixmap(px, px)
    pixmap.fill(Qt.GlobalColor.transparent)
    if renderer.isValid():
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter, QRectF(0, 0, px, px))
        painter.end()
    return pixmap


def icon_pixmap(name: str, color: str, size: int = 18, dpr: float = 2.0) -> QPixmap:
    """Render a crisp HiDPI vector icon pixmap for ``name`` in ``color``."""
    safe_dpr = max(1.0, float(dpr))
    px = max(1, int(round(size * safe_dpr)))
    raw = _render_svg_bytes(name, color, px)
    pix = QPixmap(raw)
    pix.setDevicePixelRatio(safe_dpr)
    return pix


def get_icon(name: str, color: str, size: int = 18) -> QIcon:
    """Build a QIcon containing 1x and 2x rendered frames for crisp HiDPI display."""
    icon = QIcon()
    icon.addPixmap(icon_pixmap(name, color, size=size, dpr=1.0))
    icon.addPixmap(icon_pixmap(name, color, size=size, dpr=2.0))
    return icon


def brand_logo_pixmap(size: int = 36, dpr: float = 2.0) -> QPixmap:
    """Render resources/cinora.svg cleanly at exact logical ``size``."""
    path = resource_path("resources/cinora.svg")
    px = max(1, int(round(size * max(1.0, dpr))))
    pixmap = QPixmap(px, px)
    pixmap.fill(Qt.GlobalColor.transparent)
    if path.exists():
        renderer = QSvgRenderer(str(path))
        if renderer.isValid():
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            renderer.render(painter, QRectF(0, 0, px, px))
            painter.end()
    pixmap.setDevicePixelRatio(max(1.0, dpr))
    return pixmap
