"""Calm deep slate-indigo Sidebar with sliding active indicator & responsive rail mode."""
from __future__ import annotations

from typing import List, Tuple

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from cinora.config import APP_NAME, APP_TAGLINE, APP_VERSION

from ..icons import get_icon, render_brand_logo
from ..theme import (
    ANIM_FAST_MS,
    SIDEBAR_COMPACT_W,
    SIDEBAR_EXPANDED_W,
    ThemePalette,
    get_palette,
)

NAV_ITEMS: List[Tuple[str, str]] = [
    ("dashboard", "Dashboard"),
    ("organiser", "Organiser"),
    ("duplicates", "Duplicates"),
    ("history", "History"),
    ("settings", "Settings"),
]


class _NavButton(QPushButton):
    def __init__(self, key: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self.full_label = label
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(40)
        self.setText(f"  {label}")
        self.setToolTip(label)

    def set_compact(self, compact: bool) -> None:
        self.setText("" if compact else f"  {self.full_label}")


class _NavRail(QWidget):
    """Holds navigation buttons and paints a smooth sliding active pill + left bar."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._indicator_y = 0.0
        self._indicator_h = 40.0
        self._active_index = 0
        self._buttons: List[_NavButton] = []
        self._palette: ThemePalette = get_palette("light")
        self._anim = QPropertyAnimation(self, b"indicatorY", self)
        self._anim.setDuration(ANIM_FAST_MS)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def bind_buttons(self, buttons: List[_NavButton]) -> None:
        self._buttons = buttons

    def _get_y(self) -> float:
        return self._indicator_y

    def _set_y(self, y: float) -> None:
        self._indicator_y = y
        self.update()

    indicatorY = Property(float, _get_y, _set_y)  # noqa: N815

    def move_to_index(self, index: int, *, animate: bool = True) -> None:
        self._active_index = index
        if 0 <= index < len(self._buttons):
            geom = self._buttons[index].geometry()
            target = float(geom.y())
            self._indicator_h = float(geom.height()) if geom.height() > 0 else 40.0
        else:
            target = float(index * 44)
        if animate and self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(self._indicator_y)
            self._anim.setEndValue(target)
            self._anim.start()
        else:
            self._anim.stop()
            self._indicator_y = target
            self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.move_to_index(self._active_index, animate=False)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.move_to_index(self._active_index, animate=False)

    def stop(self) -> None:
        self._anim.stop()

    def apply_palette(self, p: ThemePalette) -> None:
        self._palette = p
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        p = self._palette
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        bg = QColor(255, 255, 255, 28) if not p.is_dark else QColor(125, 160, 247, 34)
        h = self._indicator_h
        painter.setBrush(bg)
        painter.drawRoundedRect(QRectF(0, self._indicator_y, self.width(), h), 10, 10)

        painter.setBrush(QColor(p.sidebar_indicator))
        painter.drawRoundedRect(QRectF(0, self._indicator_y + 10, 3, max(12.0, h - 20.0)), 1.5, 1.5)
        painter.end()


class Sidebar(QWidget):
    page_selected = Signal(int)
    theme_cycled = Signal()
    update_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette: ThemePalette = get_palette("light")
        self._active_index = 0
        self._compact = False
        self._monitoring = False
        self._update_label_text = ""
        self._theme_mode = "light"
        self.setFixedWidth(SIDEBAR_EXPANDED_W)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 22, 12, 16)
        root.setSpacing(0)

        # Brand header
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(6, 0, 6, 0)
        brand_row.setSpacing(10)

        self._logo = QLabel()
        self._logo.setFixedSize(36, 36)
        self._logo.setPixmap(render_brand_logo(36))
        brand_row.addWidget(self._logo)

        self._brand_text = QWidget()
        bt_layout = QVBoxLayout(self._brand_text)
        bt_layout.setContentsMargins(0, 0, 0, 0)
        bt_layout.setSpacing(1)
        self._title = QLabel(APP_NAME)
        self._tagline = QLabel(APP_TAGLINE.rstrip("."))
        bt_layout.addWidget(self._title)
        bt_layout.addWidget(self._tagline)
        brand_row.addWidget(self._brand_text, 1)

        root.addLayout(brand_row)
        root.addSpacing(24)

        # Navigation rail
        self._rail = _NavRail()
        rail_layout = QVBoxLayout(self._rail)
        rail_layout.setContentsMargins(0, 0, 0, 0)
        rail_layout.setSpacing(4)

        self._buttons: List[_NavButton] = []
        for idx, (key, label) in enumerate(NAV_ITEMS):
            btn = _NavButton(key, label)
            btn.clicked.connect(lambda _c=False, i=idx: self._on_click(i))
            rail_layout.addWidget(btn)
            self._buttons.append(btn)
        self._rail.bind_buttons(self._buttons)

        root.addWidget(self._rail)
        root.addStretch(1)

        # Divider
        self._divider = QWidget()
        self._divider.setFixedHeight(1)
        root.addWidget(self._divider)
        root.addSpacing(12)

        # Subtle update available link (hidden unless updater detects newer release / modified asset)
        self._update_btn = QPushButton()
        self._update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_btn.setFixedHeight(32)
        self._update_btn.clicked.connect(self.update_clicked.emit)
        self._update_btn.hide()
        root.addWidget(self._update_btn)

        # Live monitor row (HIDDEN when monitoring is off — zero redundant pill clutter!)
        self._monitor_row = QWidget()
        ml = QHBoxLayout(self._monitor_row)
        ml.setContentsMargins(6, 2, 6, 8)
        ml.setSpacing(8)
        self._monitor_dot = QLabel()
        self._monitor_dot.setFixedSize(7, 7)
        self._monitor_dot.setStyleSheet("background-color: #34D399; border-radius: 3px;")
        self._monitor_label = QLabel("Watching folder")
        self._monitor_label.setStyleSheet("color: #7CE5D4; font-size: 12px;")
        ml.addWidget(self._monitor_dot)
        ml.addWidget(self._monitor_label, 1)
        self._monitor_row.hide()
        root.addWidget(self._monitor_row)

        # Theme button
        self._theme_btn = QPushButton("  Theme  Light")
        self._theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_btn.setFixedHeight(36)
        self._theme_btn.clicked.connect(self.theme_cycled.emit)
        root.addWidget(self._theme_btn)
        root.addSpacing(10)

        # Quiet version footer
        self._footer_row = QWidget()
        fl = QHBoxLayout(self._footer_row)
        fl.setContentsMargins(6, 0, 6, 0)
        self._ver_lbl = QLabel(f"v{APP_VERSION}")
        self._off_lbl = QLabel("Offline")
        fl.addWidget(self._ver_lbl)
        fl.addStretch(1)
        fl.addWidget(self._off_lbl)
        root.addWidget(self._footer_row)

        self.set_active_index(0, animate=False)
        self.apply_palette(self._palette)

    def _on_click(self, index: int) -> None:
        self.set_active_index(index)
        self.page_selected.emit(index)

    def set_active_index(self, index: int, *, animate: bool = True) -> None:
        self._active_index = index
        for i, btn in enumerate(self._buttons):
            btn.setChecked(i == index)
        self._rail.move_to_index(index, animate=animate)
        self._style_buttons()

    def set_compact(self, compact: bool) -> None:
        if self._compact == compact:
            return
        self._compact = compact
        self.setFixedWidth(SIDEBAR_COMPACT_W if compact else SIDEBAR_EXPANDED_W)
        self._brand_text.setVisible(not compact)
        self._footer_row.setVisible(not compact)
        self._monitor_label.setVisible(not compact)
        for btn in self._buttons:
            btn.set_compact(compact)
        self._update_theme_label()
        self._refresh_update_button()

    def set_monitoring_active(self, active: bool) -> None:
        self._monitoring = active
        self._monitor_row.setVisible(active)

    def set_update_available(self, label: str = "") -> None:
        self._update_label_text = label
        self._refresh_update_button()
        self._update_btn.setVisible(bool(label))

    def _refresh_update_button(self) -> None:
        if not self._update_label_text:
            return
        self._update_btn.setIcon(get_icon("download", "#93B4FB", size=14))
        self._update_btn.setText("" if self._compact else f"  {self._update_label_text}")
        self._update_btn.setToolTip(self._update_label_text)

    def set_theme_mode(self, mode: str) -> None:
        self._theme_mode = mode
        self._update_theme_label()

    def _update_theme_label(self) -> None:
        label = {"auto": "Auto", "light": "Light", "dark": "Dark"}.get(self._theme_mode, "Light")
        icon_name = {"auto": "monitor", "light": "sun", "dark": "moon"}.get(self._theme_mode, "sun")
        self._theme_btn.setIcon(get_icon(icon_name, "#93B4FB", size=15))
        self._theme_btn.setText("" if self._compact else f"  Theme · {label}")
        self._theme_btn.setToolTip(f"Theme: {label} (click to switch)")

    def _style_buttons(self) -> None:
        p = self._palette
        for i, btn in enumerate(self._buttons):
            active = i == self._active_index
            fg = p.sidebar_text_active if active else p.sidebar_text
            icon_color = "#93B4FB" if active else "#7B8FA9"
            btn.setIcon(get_icon(btn.key, icon_color, size=17))
            btn.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none; border-radius: 10px; "
                f"color: {fg}; font-size: 13px; font-weight: {'600' if active else '500'}; "
                f"text-align: {'center' if self._compact else 'left'}; padding-left: {'0' if self._compact else '12px'}; }}"
                f"QPushButton:hover {{ background-color: {p.sidebar_hover_bg}; color: #FFFFFF; }}"
            )

    def apply_palette(self, p: ThemePalette) -> None:
        self._palette = p
        border_rule = f"border-right: 1px solid {p.sidebar_border};" if p.is_dark else "border: none;"
        self.setStyleSheet(f"Sidebar {{ background-color: {p.sidebar_bg}; {border_rule} }}")
        self._title.setStyleSheet("color: #FFFFFF; font-size: 16px; font-weight: 700;")
        self._tagline.setStyleSheet("color: #94A3B8; font-size: 11px;")
        self._divider.setStyleSheet("background-color: rgba(255, 255, 255, 18);")
        self._theme_btn.setStyleSheet(
            "QPushButton { background-color: rgba(255, 255, 255, 15); color: #E2E8F0; "
            "border: none; border-radius: 9px; font-size: 12px; font-weight: 500; padding: 0 12px; }"
            "QPushButton:hover { background-color: rgba(255, 255, 255, 28); }"
        )
        self._update_btn.setStyleSheet(
            "QPushButton { background-color: rgba(125, 160, 247, 26); color: #C7D9FD; "
            "border: none; border-radius: 8px; font-size: 12px; font-weight: 600; text-align: left; padding-left: 8px; }"
            "QPushButton:hover { background-color: rgba(125, 160, 247, 44); color: #FFFFFF; }"
        )
        self._ver_lbl.setStyleSheet("color: #64748B; font-size: 11px;")
        self._off_lbl.setStyleSheet("color: #64748B; font-size: 11px;")
        self._rail.apply_palette(p)
        self._style_buttons()
        self._update_theme_label()
        self._refresh_update_button()

    def stop_animations(self) -> None:
        self._rail.stop()
