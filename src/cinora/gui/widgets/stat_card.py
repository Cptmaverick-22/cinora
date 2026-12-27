"""Artifact-free rounded Card and animated StatCard with shimmer loading."""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPaintEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from cinora.gui.icons import icon_pixmap
from cinora.gui.theme import tokens_for
from cinora.gui.widgets.animations import NumberAnimator
from cinora.gui.widgets.loading import ShimmerSkeleton


class Card(QFrame):
    """Lightweight painted rounded card (avoids QGraphicsDropShadowEffect stutter)."""

    def __init__(self, parent: QWidget | None = None, *, hoverable: bool = False) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._theme = "auto"
        self._hoverable = hoverable
        self._hovered = False
        if hoverable:
            self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        if self._hoverable:
            self._hovered = True
            self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hoverable:
            self._hovered = False
            self.update()
        super().leaveEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        t = tokens_for(self._theme)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Subtle bottom elevation lip for crisp depth without offscreen pixmap rasterization.
        shadow_col = QColor(t["shadow"])
        shadow_col.setAlpha(18 if self._theme != "dark" else 48)
        shadow_rect = QRectF(1.0, 2.5, self.width() - 2.0, self.height() - 3.0)
        shadow_path = QPainterPath()
        shadow_path.addRoundedRect(shadow_rect, 12.0, 12.0)
        painter.fillPath(shadow_path, shadow_col)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 2.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 12.0, 12.0)
        painter.fillPath(path, QColor(t["surface"]))
        border_key = "border_strong" if self._hovered else "border"
        painter.setPen(QColor(t[border_key]))
        painter.drawPath(path)
        painter.end()


class StatCard(Card):
    """KPI card with SVG icon badge, animated count-up and shimmer loading state."""

    def __init__(
        self,
        title: str,
        *,
        icon_name: str | None = None,
        accent_key: str = "primary",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, hoverable=True)
        self._icon_name = icon_name
        self._accent_key = accent_key

        self._title = QLabel(title)
        self._title.setObjectName("StatTitle")
        self._icon_badge = QLabel()
        self._icon_badge.setFixedSize(30, 30)
        self._icon_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if not icon_name:
            self._icon_badge.hide()

        self._value = QLabel("–")
        self._value.setObjectName("StatValue")
        self._animator = NumberAnimator(self._value, self)

        self._caption = QLabel("")
        self._caption.setObjectName("Muted")
        self._caption.setWordWrap(True)

        header = QHBoxLayout()
        header.setSpacing(8)
        header.addWidget(self._title, 1)
        header.addWidget(self._icon_badge, 0, Qt.AlignmentFlag.AlignTop)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(4)
        content_layout.addLayout(header)
        content_layout.addWidget(self._value)
        content_layout.addWidget(self._caption)

        self._skeleton = ShimmerSkeleton(mode="kpi", height=84)

        self._body_stack = QStackedWidget()
        self._body_stack.addWidget(content)
        self._body_stack.addWidget(self._skeleton)
        self._body_stack.setCurrentIndex(0)

        self._footer_layout = QHBoxLayout()
        self._footer_layout.setContentsMargins(0, 4, 0, 0)
        self._footer_layout.setSpacing(8)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 15, 18, 15)
        layout.setSpacing(4)
        layout.addWidget(self._body_stack)
        layout.addLayout(self._footer_layout)
        layout.addStretch(1)

        self._apply_icon()

    def set_theme(self, theme: str) -> None:
        super().set_theme(theme)
        self._skeleton.set_theme(theme)
        self._apply_icon()

    def _apply_icon(self) -> None:
        if not self._icon_name:
            return
        t = tokens_for(self._theme)
        accent = t.get(self._accent_key, t["primary"])
        bg_map = {
            "primary": t["primary_soft"],
            "success": t["success_bg"],
            "warning": t["warning_bg"],
            "info": t["info_bg"],
            "danger": t["danger_bg"],
        }
        bg = bg_map.get(self._accent_key, t["primary_soft"])
        self._icon_badge.setStyleSheet(f"background: {bg}; border-radius: 8px;")
        self._icon_badge.setPixmap(icon_pixmap(self._icon_name, accent, size=16))

    def set_accent(self, accent_key: str) -> None:
        self._accent_key = accent_key
        self._apply_icon()

    def add_footer_widget(self, widget: QWidget) -> None:
        self._footer_layout.addWidget(widget)

    def set_loading(self, loading: bool) -> None:
        self._body_stack.setCurrentIndex(1 if loading else 0)

    def set_value(
        self,
        value: str,
        caption: str = "",
        *,
        numeric_value: float | None = None,
        formatter: Callable[[float], str] | None = None,
    ) -> None:
        self.set_loading(False)
        if numeric_value is not None and formatter is not None and self.isVisible():
            self._animator.set_target(numeric_value, formatter)
        else:
            self._animator.reset(value)
        self._caption.setText(caption)

    def stop_animations(self) -> None:
        self._animator.stop()
        self._skeleton.stop()
