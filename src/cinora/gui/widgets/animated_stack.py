"""Animated QStackedWidget with interruptible cross-fade + subtle directional slide."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPoint, QVariantAnimation, Qt
from PySide6.QtGui import QPainter, QPaintEvent, QPixmap
from PySide6.QtWidgets import QStackedWidget, QWidget


class _TransitionOverlay(QWidget):
    """Temporary snapshot overlay rendering outgoing + incoming pages smoothly."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._old_pix: QPixmap | None = None
        self._new_pix: QPixmap | None = None
        self._progress = 0.0
        self._direction = 1
        self.hide()

    def start(
        self,
        old_pix: QPixmap,
        new_pix: QPixmap,
        direction: int,
    ) -> None:
        self._old_pix = old_pix
        self._new_pix = new_pix
        self._direction = direction
        self._progress = 0.0
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.show()
        self.update()

    def set_progress(self, value: float) -> None:
        self._progress = max(0.0, min(1.0, value))
        self.update()

    def clear(self) -> None:
        self.hide()
        self._old_pix = None
        self._new_pix = None

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        if self._old_pix is None or self._new_pix is None:
            return
        painter = QPainter(self)
        p = self._progress
        offset_px = 14.0

        # Outgoing snapshot gently fades out & lifts slightly.
        old_y = int(round(-offset_px * 0.45 * self._direction * p))
        painter.setOpacity(1.0 - p)
        painter.drawPixmap(QPoint(0, old_y), self._old_pix)

        # Incoming snapshot glides into place & fades in smoothly.
        new_y = int(round(offset_px * self._direction * (1.0 - p)))
        painter.setOpacity(p)
        painter.drawPixmap(QPoint(0, new_y), self._new_pix)
        painter.end()


class AnimatedStackedWidget(QStackedWidget):
    """Drop-in QStackedWidget replacement with silky zero-effect-conflict transitions."""

    def __init__(self, parent: QWidget | None = None, *, duration: int = 190) -> None:
        super().__init__(parent)
        self._duration = duration
        self._overlay = _TransitionOverlay(self)
        self._anim: QVariantAnimation | None = None

    def stop_transition(self) -> None:
        if self._anim is not None:
            self._anim.stop()
            self._anim = None
        self._overlay.clear()

    def transition_to(self, index: int, *, animate: bool = True) -> None:
        if index < 0 or index >= self.count():
            return
        previous = self.currentIndex()
        if index == previous:
            return
        if not animate or not self.isVisible() or self.width() <= 0 or self.height() <= 0:
            self.stop_transition()
            super().setCurrentIndex(index)
            return

        direction = 1 if index > previous else -1
        old_pix = self.grab()
        self.stop_transition()
        super().setCurrentIndex(index)
        incoming = self.widget(index)
        if incoming is not None:
            incoming.resize(self.size())
            if incoming.layout() is not None:
                incoming.layout().activate()
        new_pix = self.grab()

        self._overlay.start(old_pix, new_pix, direction)
        anim = QVariantAnimation(self)
        anim.setDuration(self._duration)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.valueChanged.connect(lambda val: self._overlay.set_progress(float(val)))

        def _finish() -> None:
            if self._anim is anim:
                self._anim = None
            self._overlay.clear()

        anim.finished.connect(_finish)
        self._anim = anim
        anim.start()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._overlay.isVisible():
            self.stop_transition()
