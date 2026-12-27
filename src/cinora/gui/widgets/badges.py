"""Calm unboxed status labels, smooth ToggleSwitch, and animated ToastBanner."""
from __future__ import annotations

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from ..icons import get_icon, render_pixmap
from ..theme import ANIM_FAST_MS, ThemePalette, get_palette


class StatusLabel(QWidget):
    """Unboxed semantic status indicator replacing repeated rounded pill badges."""

    def __init__(self, text: str = "Completed", tone: str = "success", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._text = text
        self._tone = tone
        self._palette: ThemePalette = get_palette("light")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)

        self._icon = QLabel()
        self._icon.setFixedSize(14, 14)
        self._label = QLabel(text)

        layout.addWidget(self._icon)
        layout.addWidget(self._label)
        self.apply_palette(self._palette)

    def set_status(self, text: str, tone: str = "success") -> None:
        self._text = text
        self._tone = tone
        self._label.setText(text)
        self.apply_palette(self._palette)

    def apply_palette(self, p: ThemePalette) -> None:
        self._palette = p
        if self._tone == "success":
            fg, icon_name = p.success, "check_circle"
        elif self._tone == "warning":
            fg, icon_name = p.warning, "alert"
        elif self._tone == "danger":
            fg, icon_name = p.danger, "alert"
        elif self._tone == "accent":
            fg, icon_name = p.accent, "download"
        else:
            fg, icon_name = p.text_muted, "undo"

        self._icon.setPixmap(render_pixmap(icon_name, fg, size=13))
        self._label.setStyleSheet(f"color: {fg}; font-size: 12px; font-weight: 500;")


class ToggleSwitch(QWidget):
    """Smooth animated pill toggle switch (40x22) with accessible focus."""

    toggled = Signal(bool)

    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._checked = checked
        self._offset = 1.0 if checked else 0.0
        self._palette: ThemePalette = get_palette("light")
        self.setFixedSize(40, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._anim = QPropertyAnimation(self, b"thumbOffset", self)
        self._anim.setDuration(ANIM_FAST_MS)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_offset(self) -> float:
        return self._offset

    def _set_offset(self, val: float) -> None:
        self._offset = val
        self.update()

    thumbOffset = Property(float, _get_offset, _set_offset)  # noqa: N815

    def isChecked(self) -> bool:  # noqa: N802
        return self._checked

    def setChecked(self, checked: bool, *, animate: bool = True) -> None:  # noqa: N802
        if self._checked == checked:
            return
        self._checked = checked
        if animate and self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(self._offset)
            self._anim.setEndValue(1.0 if checked else 0.0)
            self._anim.start()
        else:
            self._anim.stop()
            self._offset = 1.0 if checked else 0.0
            self.update()
        if not self.signalsBlocked():
            self.toggled.emit(checked)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self.isEnabled() and event.button() == Qt.MouseButton.LeftButton:
            self.setChecked(not self._checked)
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self.isEnabled() and event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return):
            self.setChecked(not self._checked)
        else:
            super().keyPressEvent(event)

    def apply_palette(self, p: ThemePalette) -> None:
        self._palette = p
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(40, 22)

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        p = self._palette
        c_off = QColor(p.toggle_track_off)
        c_on = QColor(p.accent if self.isEnabled() else p.border_strong)
        t = self._offset
        track_color = QColor(
            int(c_off.red() + (c_on.red() - c_off.red()) * t),
            int(c_off.green() + (c_on.green() - c_off.green()) * t),
            int(c_off.blue() + (c_on.blue() - c_off.blue()) * t),
        )

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track_color)
        painter.drawRoundedRect(QRectF(0, 0, 40, 22), 11, 11)

        thumb_x = 3.0 + (40.0 - 16.0 - 6.0) * t
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(thumb_x, 3.0, 16.0, 16.0))
        painter.end()


class ToastBanner(QWidget):
    """Floating bottom-right toast banner with smooth opacity fade."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette: ThemePalette = get_palette("light")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.hide()

        self._opacity = QGraphicsOpacityEffect(self)
        self._opacity.setOpacity(0.0)
        self.setGraphicsEffect(self._opacity)

        self._fade = QPropertyAnimation(self._opacity, b"opacity", self)
        self._fade.setDuration(180)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.finished.connect(self._on_fade_finished)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.dismiss)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 10, 10)
        layout.setSpacing(10)

        self._icon = QLabel()
        self._icon.setFixedSize(16, 16)
        self._msg = QLabel()
        self._msg.setWordWrap(True)
        self._close = QPushButton()
        self._close.setObjectName("IconButton")
        self._close.setFixedSize(24, 24)
        self._close.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close.clicked.connect(self.dismiss)

        layout.addWidget(self._icon)
        layout.addWidget(self._msg, 1)
        layout.addWidget(self._close)

    def show_message(self, message: str, tone: str = "info", duration_ms: int = 3800) -> None:
        p = self._palette
        if tone == "success":
            color, icon = p.success, "check_circle"
        elif tone in ("warning", "error"):
            color, icon = (p.danger if tone == "error" else p.warning), "alert"
        elif tone == "update":
            color, icon = p.accent, "download"
        else:
            color, icon = p.accent, "shield_check"
        self._icon.setPixmap(render_pixmap(icon, color, size=15))
        self._close.setIcon(get_icon("close", p.text_muted, size=13))
        self._msg.setText(message)
        self.setStyleSheet(
            f"ToastBanner {{ background-color: {p.surface}; border: 1px solid {p.border_strong}; "
            f"border-radius: 10px; }}"
        )
        self._msg.setStyleSheet(f"color: {p.text_primary}; font-size: 13px; font-weight: 500;")
        self.adjustSize()
        self.setFixedWidth(min(400, max(280, self.sizeHint().width() + 24)))
        self.reposition()
        self.show()
        self.raise_()

        self._fade.stop()
        self._fade.setStartValue(self._opacity.opacity())
        self._fade.setEndValue(1.0)
        self._fade.start()
        if duration_ms > 0:
            self._timer.start(duration_ms)
        else:
            self._timer.stop()

    def dismiss(self) -> None:
        self._timer.stop()
        self._fade.stop()
        if not self.isVisible():
            return
        self._fade.setStartValue(self._opacity.opacity())
        self._fade.setEndValue(0.0)
        self._fade.start()

    def stop(self) -> None:
        self._timer.stop()
        self._fade.stop()

    def _on_fade_finished(self) -> None:
        if self._opacity.opacity() <= 0.01:
            self.hide()

    def reposition(self) -> None:
        if self.parentWidget() is None:
            return
        pw = self.parentWidget().width()
        ph = self.parentWidget().height()
        self.move(max(12, pw - self.width() - 20), max(12, ph - self.height() - 20))

    def _reposition(self) -> None:
        self.reposition()

    def apply_palette(self, p: ThemePalette) -> None:
        self._palette = p
        if self.isVisible():
            self.setStyleSheet(
                f"ToastBanner {{ background-color: {p.surface}; border: 1px solid {p.border_strong}; "
                f"border-radius: 10px; }}"
            )
            self._msg.setStyleSheet(f"color: {p.text_primary}; font-size: 13px; font-weight: 500;")
            self._close.setIcon(get_icon("close", p.text_muted, size=13))
