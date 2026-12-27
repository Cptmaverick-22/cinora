"""Left navigation sidebar with brand mark, SVG icons & sliding active pill."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPaintEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from cinora.config import APP_NAME, APP_TAGLINE, APP_VERSION
from cinora.gui.icons import brand_logo_pixmap, get_icon
from cinora.gui.theme import tokens_for
from cinora.gui.widgets.badges import StatusBadge


class _ActivePill(QWidget):
    """Smoothly animated highlight capsule gliding behind the active nav button."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._color = QColor("#4A74D1")
        self._accent = QColor("#B7A6EA")

    def set_colors(self, fill: str, accent: str) -> None:
        self._color = QColor(fill)
        self._accent = QColor(accent)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect().adjusted(0, 0, 0, 0), 10, 10)
        painter.fillPath(path, self._color)
        # Subtle left accent notch for crisp Windows 11 navigation polish.
        notch = QPainterPath()
        notch.addRoundedRect(0, 9, 3, max(8, self.height() - 18), 1.5, 1.5)
        painter.fillPath(notch, self._accent)
        painter.end()


class Sidebar(QFrame):
    """Brand header, SVG navigation buttons, sliding indicator and theme footer."""

    page_selected = Signal(int)
    theme_toggled = Signal()

    def __init__(self, items: list[tuple[str, str]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(226)
        self._theme = "auto"
        self._theme_mode = "auto"
        self._items = list(items)
        self._buttons: list[QPushButton] = []
        self._active_index = 0
        self._pill_anim: QPropertyAnimation | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 20, 16, 16)
        layout.setSpacing(6)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        self._logo = QLabel()
        self._logo.setFixedSize(36, 36)
        self._logo.setPixmap(brand_logo_pixmap(36))
        title_box = QVBoxLayout()
        title_box.setSpacing(0)
        name = QLabel(APP_NAME)
        name.setObjectName("AppName")
        tagline = QLabel(APP_TAGLINE)
        tagline.setObjectName("Tagline")
        title_box.addWidget(name)
        title_box.addWidget(tagline)
        brand_row.addWidget(self._logo)
        brand_row.addLayout(title_box, 1)
        layout.addLayout(brand_row)
        layout.addSpacing(20)

        self._nav_container = QWidget()
        self._nav_container.setStyleSheet("background: transparent;")
        self._pill = _ActivePill(self._nav_container)
        self._pill.lower()

        nav_layout = QVBoxLayout(self._nav_container)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(4)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        for index, (icon_name, label) in enumerate(items):
            button = QPushButton(f"  {label}")
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.setMinimumHeight(40)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            self._group.addButton(button, index)
            self._buttons.append(button)
            nav_layout.addWidget(button)
        self._group.idClicked.connect(self._on_nav_clicked)
        layout.addWidget(self._nav_container)

        layout.addStretch(1)

        self._monitor_badge = StatusBadge("Monitor: Off", variant="neutral", dot=True, pulsing=False)
        layout.addWidget(self._monitor_badge, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addSpacing(6)

        self._theme_button = QPushButton()
        self._theme_button.setObjectName("SidebarFooterBtn")
        self._theme_button.setMinimumHeight(36)
        self._theme_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_button.clicked.connect(self.theme_toggled)
        layout.addWidget(self._theme_button)

        footer_meta = QLabel(f"v{APP_VERSION} · 100% Offline")
        footer_meta.setObjectName("VersionTag")
        footer_meta.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addSpacing(4)
        layout.addWidget(footer_meta)

        self._apply_visuals()

    def _on_nav_clicked(self, index: int) -> None:
        self.select(index, animate=True)
        self.page_selected.emit(index)

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self._apply_visuals()

    def _apply_visuals(self) -> None:
        t = tokens_for(self._theme)
        self._pill.set_colors(t["nav_active"], t["lavender"])
        self._refresh_nav_icons()
        self.set_theme_name(self._theme_mode)
        self._monitor_badge.set_theme(self._theme)

    def _refresh_nav_icons(self) -> None:
        t = tokens_for(self._theme)
        for idx, (button, (icon_name, _label)) in enumerate(zip(self._buttons, self._items)):
            color = "#FFFFFF" if idx == self._active_index else t["sidebar_muted"]
            button.setIcon(get_icon(icon_name, color, size=17))

    def _move_pill(self, index: int, *, animate: bool) -> None:
        if index < 0 or index >= len(self._buttons):
            return
        target_btn = self._buttons[index]
        target = target_btn.geometry()
        if target.width() <= 0 or target.height() <= 0:
            return
        if self._pill_anim is not None:
            self._pill_anim.stop()
            self._pill_anim = None
        if not animate or not self.isVisible() or not self._pill.isVisible():
            self._pill.setGeometry(target)
            self._pill.show()
            self._pill.lower()
            return
        anim = QPropertyAnimation(self._pill, b"geometry", self)
        anim.setDuration(190)
        anim.setStartValue(self._pill.geometry())
        anim.setEndValue(QRect(target))
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.start()
        self._pill_anim = anim

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._move_pill(self._active_index, animate=False)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._move_pill(self._active_index, animate=False)

    def select(self, index: int, *, animate: bool = False) -> None:
        """Highlight a page button (does not emit page_selected)."""
        button = self._group.button(index)
        if button is None:
            return
        self._active_index = index
        button.setChecked(True)
        self._refresh_nav_icons()
        self._move_pill(index, animate=animate)

    def set_theme_name(self, theme: str) -> None:
        """Show the active theme mode and what clicking it will cycle to."""
        self._theme_mode = theme
        t = tokens_for(self._theme)
        if theme == "auto":
            self._theme_button.setText("  Theme: Auto")
            self._theme_button.setIcon(get_icon("theme_auto", t["sidebar_text"], size=15))
            self._theme_button.setToolTip("Following system theme — click for Light")
        elif theme == "light":
            self._theme_button.setText("  Theme: Light")
            self._theme_button.setIcon(get_icon("sun", t["sidebar_text"], size=15))
            self._theme_button.setToolTip("Light theme — click for Dark")
        else:
            self._theme_button.setText("  Theme: Dark")
            self._theme_button.setIcon(get_icon("moon", t["sidebar_text"], size=15))
            self._theme_button.setToolTip("Dark theme — click for Auto")

    def set_monitoring_status(self, status: str) -> None:
        if status == "Active":
            self._monitor_badge.set_status("Monitor: Active", variant="success", dot=True, pulsing=True)
        elif status == "Paused":
            self._monitor_badge.set_status("Monitor: Paused", variant="warning", dot=True, pulsing=False)
        else:
            self._monitor_badge.set_status("Monitor: Off", variant="neutral", dot=True, pulsing=False)

    def stop_animations(self) -> None:
        if self._pill_anim is not None:
            self._pill_anim.stop()
            self._pill_anim = None
        self._monitor_badge.stop()
