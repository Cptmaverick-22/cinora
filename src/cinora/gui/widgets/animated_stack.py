"""Cross-fade AnimatedStackedWidget with fast cancellation for snappy page switching."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation
from PySide6.QtWidgets import QGraphicsOpacityEffect, QStackedWidget, QWidget

from ..theme import ANIM_NORMAL_MS


class AnimatedStackedWidget(QStackedWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._anim: QPropertyAnimation | None = None
        self._target: QWidget | None = None

    def stop_transition(self) -> None:
        if self._anim is not None:
            self._anim.stop()
            self._anim = None
        if self._target is not None:
            self._target.setGraphicsEffect(None)
            self._target = None

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        if index == self.currentIndex() or index < 0 or index >= self.count():
            return
        self.stop_transition()
        super().setCurrentIndex(index)
        page = self.widget(index)
        if page is None or not self.isVisible():
            return

        effect = QGraphicsOpacityEffect(page)
        effect.setOpacity(0.0)
        page.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(ANIM_NORMAL_MS)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def _cleanup() -> None:
            if self._target is page:
                page.setGraphicsEffect(None)
                self._target = None
            if self._anim is anim:
                self._anim = None

        anim.finished.connect(_cleanup)
        self._target = page
        self._anim = anim
        anim.start()
