"""Clean KPI StatCard widget with animated cubic count-up."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QVariantAnimation
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ..theme import ANIM_COUNT_MS, ThemePalette, get_palette
from .card import Card


class StatCard(Card):
    """Flat KPI summary card with label, tabular numeric value, and quiet subtitle."""

    def __init__(self, label: str, value: str = "0", subtitle: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent, padding=(20, 16, 20, 16))
        self._current_int = 0
        self._anim: QVariantAnimation | None = None
        layout: QVBoxLayout = self.content_layout()
        layout.setSpacing(6)

        self._label = QLabel(label)
        self._value = QLabel(value)
        self._sub = QLabel(subtitle)

        layout.addWidget(self._label)
        layout.addWidget(self._value)
        layout.addWidget(self._sub)
        self.apply_palette(get_palette("light"))

    def set_value_animated(self, target: int) -> None:
        if self._anim is not None:
            self._anim.stop()
        if not self.isVisible() or target == self._current_int:
            self._current_int = target
            self._value.setText(f"{target:,}")
            return
        anim = QVariantAnimation(self)
        anim.setDuration(ANIM_COUNT_MS)
        anim.setStartValue(self._current_int)
        anim.setEndValue(target)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.valueChanged.connect(lambda v: self._value.setText(f"{int(v):,}"))
        anim.finished.connect(lambda: setattr(self, "_current_int", target))
        self._anim = anim
        anim.start()

    def set_value_text(self, text: str) -> None:
        if self._anim is not None:
            self._anim.stop()
        self._value.setText(text)

    def set_subtitle(self, text: str) -> None:
        self._sub.setText(text)

    def stop_animations(self) -> None:
        if self._anim is not None:
            self._anim.stop()
            self._anim = None

    def apply_palette(self, p: ThemePalette) -> None:
        super().apply_palette(p)
        self._label.setStyleSheet(f"font-size: 12px; font-weight: 500; color: {p.text_muted};")
        self._value.setStyleSheet(
            f'font-family: "Segoe UI Variable Display", "Segoe UI", sans-serif; '
            f"font-size: 26px; font-weight: 700; color: {p.text_primary};"
        )
        self._sub.setStyleSheet(f"font-size: 12px; color: {p.text_muted};")
