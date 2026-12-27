"""Smooth loading widgets: ShimmerSkeleton, SpinnerWidget and SmoothProgressBar."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QRectF, QTimer, QVariantAnimation, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from cinora.gui.theme import tokens_for


class ShimmerSkeleton(QWidget):
    """60 FPS diagonal shimmer placeholder active strictly while visible."""

    def __init__(
        self,
        *,
        mode: str = "rows",
        rows: int = 5,
        cols: int = 4,
        height: int | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._mode = mode
        self._rows = max(1, rows)
        self._cols = max(1, cols)
        self._theme = "auto"
        self._phase = -0.35
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        if height is not None:
            self.setMinimumHeight(height)

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self.update()

    def _tick(self) -> None:
        self._phase += 0.024
        if self._phase > 1.35:
            self._phase = -0.35
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()

    def stop(self) -> None:
        self._timer.stop()

    def _make_brush(self) -> QLinearGradient:
        t = tokens_for(self._theme)
        base = QColor(t["shimmer_base"])
        hi = QColor(t["shimmer_highlight"])
        w = max(self.width(), 120)
        grad = QLinearGradient((self._phase - 0.3) * w, 0, (self._phase + 0.3) * w, self.height() * 0.35)
        grad.setColorAt(0.0, base)
        grad.setColorAt(0.5, hi)
        grad.setColorAt(1.0, base)
        return grad

    def _draw_pill(self, painter: QPainter, brush: QLinearGradient, rect: QRectF, radius: float = 6.0) -> None:
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        painter.fillPath(path, brush)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        brush = self._make_brush()
        w = float(self.width())
        h = float(self.height())

        if self._mode == "kpi":
            self._draw_pill(painter, brush, QRectF(0, 4, min(110.0, w * 0.55), 11), 5)
            self._draw_pill(painter, brush, QRectF(0, 26, min(140.0, w * 0.68), 26), 8)
            self._draw_pill(painter, brush, QRectF(0, 62, min(155.0, w * 0.78), 10), 5)
        elif self._mode == "chart":
            row_h = max(24.0, (h - 4.0) / self._rows)
            widths = (0.92, 0.74, 0.58, 0.42, 0.30, 0.22)
            for i in range(self._rows):
                y = i * row_h + (row_h - 14.0) * 0.5
                lbl_w = min(105.0, w * 0.24)
                tail_w = min(76.0, w * 0.16)
                bar_x = lbl_w + 14.0
                bar_max = max(40.0, w - bar_x - tail_w - 14.0)
                ratio = widths[i % len(widths)]
                self._draw_pill(painter, brush, QRectF(0, y, lbl_w, 12), 5)
                self._draw_pill(painter, brush, QRectF(bar_x, y + 2, bar_max * ratio, 8), 4)
                self._draw_pill(painter, brush, QRectF(w - tail_w, y, tail_w, 12), 5)
        elif self._mode == "table":
            # Header strip
            self._draw_pill(painter, brush, QRectF(4, 4, w - 8, 22), 6)
            y = 38.0
            row_h = 36.0
            max_rows = min(self._rows, max(1, int((h - y) // row_h) + 1))
            fractions = [0.16, 0.34, 0.18, 0.32] if self._cols == 4 else [1.0 / self._cols] * self._cols
            for r in range(max_rows):
                x = 8.0
                avail = max(60.0, w - 16.0)
                for c, frac in enumerate(fractions[: self._cols]):
                    cw = avail * frac
                    pill_w = cw * (0.72 if (r + c) % 2 == 0 else 0.56)
                    self._draw_pill(painter, brush, QRectF(x, y + 9, max(24.0, pill_w - 12), 12), 5)
                    x += cw
                y += row_h
        else:
            row_h = max(32.0, h / self._rows)
            for i in range(self._rows):
                y = i * row_h + 6.0
                self._draw_pill(painter, brush, QRectF(4, y, 22, 22), 11)
                self._draw_pill(painter, brush, QRectF(36, y + 2, w * (0.58 if i % 2 == 0 else 0.44), 11), 5)
                self._draw_pill(painter, brush, QRectF(36, y + 18, w * 0.28, 8), 4)
        painter.end()


class SpinnerWidget(QWidget):
    """Crisp Windows 11-style rotating vector arc spinner (runs only while visible)."""

    def __init__(self, size: int = 18, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._size = size
        self._angle = 0.0
        self._theme = "auto"
        self._color_override: str | None = None
        self.setFixedSize(size, size)
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self.update()

    def set_color(self, color: str | None) -> None:
        self._color_override = color
        self.update()

    def _tick(self) -> None:
        self._angle = (self._angle + 7.5) % 360.0
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()

    def stop(self) -> None:
        self._timer.stop()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        t = tokens_for(self._theme)
        track_col = QColor(t["track"])
        arc_col = QColor(self._color_override or t["primary"])
        stroke = max(2.0, self._size * 0.12)
        inset = stroke * 0.65
        rect = QRectF(inset, inset, self.width() - inset * 2, self.height() - inset * 2)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(track_col, stroke, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawEllipse(rect)

        pen.setColor(arc_col)
        painter.setPen(pen)
        painter.drawArc(rect, int((90 - self._angle) * 16), int(-105 * 16))
        painter.end()


class SmoothProgressBar(QWidget):
    """Rounded progress bar with interpolated determinate fill & silky indeterminate shimmer."""

    def __init__(
        self,
        *,
        height: int = 8,
        accent: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._bar_height = height
        self._accent = accent
        self._theme = "auto"
        self._min = 0.0
        self._max = 100.0
        self._target = 0.0
        self._visual = 0.0
        self._indeterminate = False
        self._phase = -0.35

        self._value_anim = QVariantAnimation(self)
        self._value_anim.setDuration(190)
        self._value_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._value_anim.valueChanged.connect(self._on_anim_value)

        self._indet_timer = QTimer(self)
        self._indet_timer.setInterval(16)
        self._indet_timer.timeout.connect(self._tick_indet)

        self.setFixedHeight(height)
        self.setMinimumWidth(40)

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self.update()

    def set_accent(self, color: str | None) -> None:
        self._accent = color
        self.update()

    def setRange(self, minimum: int, maximum: int) -> None:  # noqa: N802 - Qt API parity
        if minimum == 0 and maximum == 0:
            self._indeterminate = True
            self._value_anim.stop()
            if self.isVisible() and not self._indet_timer.isActive():
                self._indet_timer.start()
            self.update()
            return
        self._indeterminate = False
        self._indet_timer.stop()
        self._min = float(minimum)
        self._max = float(max(maximum, minimum + 1))
        self.update()

    def setValue(self, value: int, *, animate: bool = True) -> None:  # noqa: N802
        clamped = max(self._min, min(self._max, float(value)))
        self._target = clamped
        if self._indeterminate:
            return
        if not animate or not self.isVisible():
            self._value_anim.stop()
            self._visual = clamped
            self.update()
            return
        self._value_anim.stop()
        self._value_anim.setStartValue(self._visual)
        self._value_anim.setEndValue(clamped)
        self._value_anim.start()

    def value(self) -> int:
        return int(round(self._target))

    def visual_value(self) -> float:
        return self._visual

    def is_indeterminate(self) -> bool:
        return self._indeterminate

    def _on_anim_value(self, val: object) -> None:
        self._visual = float(val)
        self.update()

    def _tick_indet(self) -> None:
        self._phase += 0.022
        if self._phase > 1.35:
            self._phase = -0.35
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._indeterminate and not self._indet_timer.isActive():
            self._indet_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._indet_timer.stop()

    def stop(self) -> None:
        self._value_anim.stop()
        self._indet_timer.stop()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        t = tokens_for(self._theme)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = self.height() * 0.5
        rect = QRectF(0, 0, self.width(), self.height())
        track_path = QPainterPath()
        track_path.addRoundedRect(rect, radius, radius)
        painter.fillPath(track_path, QColor(t["track"]))

        accent = QColor(self._accent or t["primary"])
        painter.setClipPath(track_path)
        if self._indeterminate:
            seg_w = max(48.0, self.width() * 0.34)
            x = (self._phase - 0.17) * self.width()
            grad = QLinearGradient(x, 0, x + seg_w, 0)
            transparent = QColor(accent)
            transparent.setAlpha(0)
            grad.setColorAt(0.0, transparent)
            grad.setColorAt(0.35, accent)
            grad.setColorAt(0.65, QColor(t["lavender"]))
            grad.setColorAt(1.0, transparent)
            painter.fillRect(QRectF(x, 0, seg_w, self.height()), grad)
        else:
            span = max(1e-6, self._max - self._min)
            frac = max(0.0, min(1.0, (self._visual - self._min) / span))
            fill_w = self.width() * frac
            if fill_w > 0.5:
                fill_rect = QRectF(0, 0, max(fill_w, self.height()), self.height())
                fill_path = QPainterPath()
                fill_path.addRoundedRect(fill_rect, radius, radius)
                painter.fillPath(fill_path, accent)
        painter.end()
