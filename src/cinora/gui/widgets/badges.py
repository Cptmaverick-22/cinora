"""Pill StatusBadge (with optional live pulsing dot) and smooth ToggleSwitch."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QRectF, QSize, QTimer, QVariantAnimation, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPaintEvent
from PySide6.QtWidgets import QAbstractButton, QWidget

from cinora.gui.theme import tokens_for


class StatusBadge(QWidget):
    """Compact semantic status pill with optional animated pulse dot."""

    def __init__(
        self,
        text: str = "",
        *,
        variant: str = "neutral",
        dot: bool = False,
        pulsing: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._text = text
        self._variant = variant
        self._dot = dot
        self._pulsing = pulsing
        self._theme = "auto"
        self._pulse_phase = 0.0
        self._pulse_dir = 1.0
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)
        self.setFixedHeight(22)

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self.update()

    def set_status(
        self,
        text: str,
        *,
        variant: str = "neutral",
        dot: bool | None = None,
        pulsing: bool | None = None,
    ) -> None:
        self._text = text
        self._variant = variant
        if dot is not None:
            self._dot = dot
        if pulsing is not None:
            self._pulsing = pulsing
        self._sync_timer()
        self.updateGeometry()
        self.update()

    def _sync_timer(self) -> None:
        if self._pulsing and self.isVisible():
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()

    def _tick(self) -> None:
        self._pulse_phase += 0.075 * self._pulse_dir
        if self._pulse_phase >= 1.0:
            self._pulse_phase = 1.0
            self._pulse_dir = -1.0
        elif self._pulse_phase <= 0.0:
            self._pulse_phase = 0.0
            self._pulse_dir = 1.0
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._sync_timer()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()

    def stop(self) -> None:
        self._timer.stop()

    def _colors(self) -> tuple[QColor, QColor]:
        t = tokens_for(self._theme)
        mapping = {
            "success": (t["success"], t["success_bg"]),
            "warning": (t["warning"], t["warning_bg"]),
            "danger": (t["danger"], t["danger_bg"]),
            "info": (t["info"], t["info_bg"]),
            "accent": (t["primary"], t["primary_soft"]),
            "neutral": (t["muted"], t["track"]),
        }
        fg, bg = mapping.get(self._variant, (t["muted"], t["track"]))
        return QColor(fg), QColor(bg)

    def _font(self) -> QFont:
        font = QFont(self.font())
        font.setPointSizeF(8.2)
        font.setWeight(QFont.Weight.DemiBold)
        return font

    def sizeHint(self) -> QSize:  # noqa: N802
        fm = QFontMetrics(self._font())
        extra = 14 if self._dot else 0
        w = fm.horizontalAdvance(self._text) + 18 + extra
        return QSize(max(44, w), 22)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        fg, bg = self._colors()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        path = QPainterPath()
        path.addRoundedRect(rect, rect.height() * 0.5, rect.height() * 0.5)
        painter.fillPath(path, bg)

        x = 9.0
        if self._dot:
            cy = rect.center().y()
            if self._pulsing:
                halo = QColor(fg)
                halo.setAlpha(int(45 + 65 * self._pulse_phase))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(halo)
                r = 4.2 + 2.4 * self._pulse_phase
                painter.drawEllipse(QRectF(x + 3.5 - r, cy - r, r * 2, r * 2))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fg)
            painter.drawEllipse(QRectF(x, cy - 3.2, 6.4, 6.4))
            x += 12.0

        painter.setFont(self._font())
        painter.setPen(fg)
        text_rect = QRectF(x, 0, self.width() - x - 8.0, self.height())
        flags = Qt.AlignmentFlag.AlignVCenter | (
            Qt.AlignmentFlag.AlignLeft if self._dot else Qt.AlignmentFlag.AlignCenter
        )
        painter.drawText(text_rect, flags, self._text)
        painter.end()


def _lerp_color(c1: QColor, c2: QColor, t: float) -> QColor:
    return QColor(
        int(c1.red() + (c2.red() - c1.red()) * t),
        int(c1.green() + (c2.green() - c1.green()) * t),
        int(c1.blue() + (c2.blue() - c1.blue()) * t),
    )


class ToggleSwitch(QAbstractButton):
    """Smooth Windows 11-style pill switch compatible with QCheckBox API."""

    _TRACK_W = 38
    _TRACK_H = 20

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme = "auto"
        self._pos = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)
        self.toggled.connect(self._animate_to)

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self.update()

    def setChecked(self, checked: bool) -> None:  # noqa: N802
        super().setChecked(checked)
        if not self.isVisible():
            self._anim.stop()
            self._pos = 1.0 if checked else 0.0
            self.update()

    def _animate_to(self, checked: bool) -> None:
        target = 1.0 if checked else 0.0
        if not self.isVisible():
            self._anim.stop()
            self._pos = target
            self.update()
            return
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(target)
        self._anim.start()

    def _on_anim(self, val: object) -> None:
        self._pos = float(val)
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        label = self.text()
        if not label:
            return QSize(self._TRACK_W + 2, self._TRACK_H + 4)
        fm = QFontMetrics(self.font())
        return QSize(self._TRACK_W + 12 + fm.horizontalAdvance(label), max(26, fm.height() + 8))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        t = tokens_for(self._theme)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        y = (self.height() - self._TRACK_H) * 0.5
        track_rect = QRectF(1, y, self._TRACK_W, self._TRACK_H)
        off_col = QColor(t["disabled"] if not self.isEnabled() else t["border_strong"])
        on_col = QColor(t["disabled"] if not self.isEnabled() else t["primary"])
        track_col = _lerp_color(off_col, on_col, self._pos)

        path = QPainterPath()
        path.addRoundedRect(track_rect, self._TRACK_H * 0.5, self._TRACK_H * 0.5)
        painter.fillPath(path, track_col)

        thumb_d = self._TRACK_H - 6
        thumb_x = 4.0 + (self._TRACK_W - thumb_d - 6.0) * self._pos
        thumb_y = y + 3.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(thumb_x, thumb_y, thumb_d, thumb_d))

        if self.text():
            painter.setPen(QColor(t["muted"] if not self.isEnabled() else t["text"]))
            painter.setFont(self.font())
            text_rect = QRectF(self._TRACK_W + 10, 0, self.width() - self._TRACK_W - 10, self.height())
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())
        painter.end()
