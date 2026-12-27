"""Interpolated SmoothProgressBar (determinate + indeterminate) and ShimmerSkeleton."""
from __future__ import annotations

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
)
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QWidget

from ..theme import ThemePalette, get_palette


class SmoothProgressBar(QWidget):
    """Slim 6px progress bar with cubic eased value interpolation & indeterminate shimmer."""

    def __init__(self, parent: QWidget | None = None, *, height: int = 6) -> None:
        super().__init__(parent)
        self._value = 0.0
        self._indeterminate = False
        self._phase = -0.35
        self._palette: ThemePalette = get_palette("light")
        self.setFixedHeight(height)

        self._anim = QPropertyAnimation(self, b"progressValue", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._indet_timer = QTimer(self)
        self._indet_timer.setInterval(20)
        self._indet_timer.timeout.connect(self._tick_indet)

    def _get_val(self) -> float:
        return self._value

    def _set_val(self, v: float) -> None:
        self._value = max(0.0, min(100.0, v))
        self.update()

    progressValue = Property(float, _get_val, _set_val)  # noqa: N815

    def setIndeterminate(self, active: bool) -> None:  # noqa: N802
        self._indeterminate = active
        if active:
            self._anim.stop()
            if self.isVisible():
                self._indet_timer.start()
        else:
            self._indet_timer.stop()
        self.update()

    def setValue(self, value: int, *, animate: bool = True) -> None:  # noqa: N802
        if self._indeterminate:
            self.setIndeterminate(False)
        target = float(max(0, min(100, value)))
        if animate and self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(self._value)
            self._anim.setEndValue(target)
            self._anim.start()
        else:
            self._anim.stop()
            self._set_val(target)

    def value(self) -> int:
        return int(round(self._value))

    def is_indeterminate(self) -> bool:
        return self._indeterminate

    def _tick_indet(self) -> None:
        self._phase += 0.024
        if self._phase > 1.35:
            self._phase = -0.35
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        if self._indeterminate:
            self._indet_timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._indet_timer.stop()
        super().hideEvent(event)

    def stop(self) -> None:
        self._anim.stop()
        self._indet_timer.stop()

    def apply_palette(self, p: ThemePalette) -> None:
        self._palette = p
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        p = self._palette
        w = float(self.width())
        h = float(self.height())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(p.border_subtle))
        painter.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)

        if self._indeterminate:
            seg = max(60.0, w * 0.34)
            x = (self._phase - 0.17) * w
            grad = QLinearGradient(x, 0, x + seg, 0)
            transparent = QColor(p.accent)
            transparent.setAlpha(0)
            grad.setColorAt(0.0, transparent)
            grad.setColorAt(0.5, QColor(p.accent))
            grad.setColorAt(1.0, transparent)
            painter.setBrush(grad)
            painter.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
        elif self._value > 0:
            fw = max(h, w * (self._value / 100.0))
            painter.setBrush(QColor(p.accent))
            painter.drawRoundedRect(QRectF(0, 0, fw, h), h / 2, h / 2)
        painter.end()


class ShimmerSkeleton(QWidget):
    """Subtle animated shimmer bar placeholder shown during scans."""

    def __init__(self, height: int = 16, radius: int = 6, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._radius = radius
        self._phase = -0.3
        self._palette: ThemePalette = get_palette("light")
        self.setFixedHeight(height)

        self._timer = QTimer(self)
        self._timer.setInterval(24)
        self._timer.timeout.connect(self._tick)

    def showEvent(self, event) -> None:  # noqa: N802
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def stop(self) -> None:
        self._timer.stop()

    def _tick(self) -> None:
        self._phase += 0.025
        if self._phase > 1.3:
            self._phase = -0.3
        self.update()

    def apply_palette(self, p: ThemePalette) -> None:
        self._palette = p
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        base = QColor("#E8EDF4") if not self._palette.is_dark else QColor("#1A2336")
        hi = QColor("#F3F6FA") if not self._palette.is_dark else QColor("#25324D")
        w = float(self.width())
        h = float(self.height())
        grad = QLinearGradient(w * (self._phase - 0.25), 0, w * (self._phase + 0.25), 0)
        grad.setColorAt(0.0, base)
        grad.setColorAt(0.5, hi)
        grad.setColorAt(1.0, base)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)
        painter.drawRoundedRect(QRectF(0, 0, w, h), self._radius, self._radius)
        painter.end()
