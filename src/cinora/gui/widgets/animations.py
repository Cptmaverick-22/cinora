"""Shared motion constants, fade helpers, number animation and ToastBanner."""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QTimer,
    QVariantAnimation,
    Qt,
)
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPaintEvent
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from cinora.gui.icons import get_icon, icon_pixmap
from cinora.gui.theme import tokens_for

DURATION_FAST = 140
DURATION_NORMAL = 220
DURATION_SLOW = 340
DURATION_STAGGER = 35
EASE_OUT = QEasingCurve.Type.OutCubic
EASE_SMOOTH = QEasingCurve.Type.InOutCubic


def fade_in_widget(
    widget: QWidget,
    *,
    duration: int = DURATION_FAST,
    start: float = 0.0,
) -> QPropertyAnimation:
    """Fade ``widget`` in and immediately remove the opacity effect when done."""
    old = getattr(widget, "_cinora_fade_anim", None)
    if old is not None:
        old.stop()
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(start)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(duration)
    anim.setStartValue(start)
    anim.setEndValue(1.0)
    anim.setEasingCurve(EASE_OUT)

    def _cleanup() -> None:
        if getattr(widget, "_cinora_fade_anim", None) is anim:
            widget.setGraphicsEffect(None)
            setattr(widget, "_cinora_fade_anim", None)

    anim.finished.connect(_cleanup)
    setattr(widget, "_cinora_fade_anim", anim)
    anim.start()
    return anim


class NumberAnimator:
    """Smoothly interpolates a numeric display value onto a QLabel."""

    def __init__(self, label: QLabel, parent: QWidget) -> None:
        self._label = label
        self._parent = parent
        self._current: float | None = None
        self._anim: QVariantAnimation | None = None

    def stop(self) -> None:
        if self._anim is not None:
            self._anim.stop()
            self._anim = None

    def set_target(
        self,
        target: float,
        formatter: Callable[[float], str],
        *,
        duration: int = DURATION_SLOW,
    ) -> None:
        self.stop()
        if self._current is None or abs(target - self._current) < 0.5:
            self._current = float(target)
            self._label.setText(formatter(self._current))
            return
        start = self._current
        anim = QVariantAnimation(self._parent)
        anim.setDuration(duration)
        anim.setStartValue(float(start))
        anim.setEndValue(float(target))
        anim.setEasingCurve(EASE_OUT)

        def _on_value(val: object) -> None:
            num = float(val)
            self._current = num
            self._label.setText(formatter(num))

        def _on_done() -> None:
            self._current = float(target)
            self._label.setText(formatter(self._current))
            if self._anim is anim:
                self._anim = None

        anim.valueChanged.connect(_on_value)
        anim.finished.connect(_on_done)
        self._anim = anim
        anim.start()

    def reset(self, text: str) -> None:
        self.stop()
        self._current = None
        self._label.setText(text)


class ToastBanner(QWidget):
    """Animated notification banner with semantic accent, icon and dismiss button."""

    _ICON_MAP = {
        "info": "info",
        "success": "check_circle",
        "warning": "alert_triangle",
        "error": "x_circle",
    }

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._variant = "info"
        self._theme = "auto"
        self._anim: QPropertyAnimation | None = None
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.dismiss)

        self._icon_lbl = QLabel()
        self._icon_lbl.setFixedSize(18, 18)
        self._text_lbl = QLabel("")
        self._text_lbl.setWordWrap(True)
        self._close_btn = QPushButton()
        self._close_btn.setObjectName("GhostBtn")
        self._close_btn.setFixedSize(26, 26)
        self._close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_btn.setToolTip("Dismiss")
        self._close_btn.clicked.connect(self.dismiss)

        row = QHBoxLayout(self)
        row.setContentsMargins(14, 10, 10, 10)
        row.setSpacing(10)
        row.addWidget(self._icon_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self._text_lbl, 1, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self._close_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self._refresh_visuals()
        self.hide()

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self._refresh_visuals()
        self.update()

    def _palette(self) -> tuple[str, str]:
        t = tokens_for(self._theme)
        mapping = {
            "success": (t["success"], t["success_bg"]),
            "warning": (t["warning"], t["warning_bg"]),
            "error": (t["danger"], t["danger_bg"]),
            "info": (t["info"], t["info_bg"]),
        }
        return mapping.get(self._variant, (t["info"], t["info_bg"]))

    def _refresh_visuals(self) -> None:
        t = tokens_for(self._theme)
        accent, _bg = self._palette()
        icon_name = self._ICON_MAP.get(self._variant, "info")
        self._icon_lbl.setPixmap(icon_pixmap(icon_name, accent, size=16))
        self._text_lbl.setStyleSheet(f"color: {t['text']}; font-weight: 500;")
        self._close_btn.setIcon(get_icon("close", t["muted"], size=13))

    def show_message(
        self,
        text: str,
        *,
        variant: str = "info",
        auto_hide_ms: int = 0,
    ) -> None:
        self._hide_timer.stop()
        if self._anim is not None:
            self._anim.stop()
            self._anim = None
        self._variant = variant
        self._text_lbl.setText(text)
        self._refresh_visuals()
        self.show()
        self.update()
        fade_in_widget(self, duration=DURATION_FAST, start=0.15)
        if auto_hide_ms > 0:
            self._hide_timer.start(auto_hide_ms)

    def dismiss(self) -> None:
        self._hide_timer.stop()
        if not self.isVisible():
            return
        if self._anim is not None:
            self._anim.stop()
        effect = QGraphicsOpacityEffect(self)
        effect.setOpacity(1.0)
        self.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(120)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.setEasingCurve(EASE_OUT)

        def _done() -> None:
            self.hide()
            self.setGraphicsEffect(None)
            if self._anim is anim:
                self._anim = None

        anim.finished.connect(_done)
        self._anim = anim
        anim.start()

    def stop_animations(self) -> None:
        self._hide_timer.stop()
        if self._anim is not None:
            self._anim.stop()
            self._anim = None
        self.setGraphicsEffect(None)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        accent, bg = self._palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, 10, 10)
        painter.fillPath(path, QColor(bg))
        border_col = QColor(accent)
        border_col.setAlpha(95)
        painter.setPen(border_col)
        painter.drawPath(path)

        # Crisp left accent strip clipped neatly inside the rounded rect.
        painter.save()
        painter.setClipPath(path)
        painter.fillRect(rect.left(), rect.top(), 4, rect.height(), QColor(accent))
        painter.restore()
        painter.end()
