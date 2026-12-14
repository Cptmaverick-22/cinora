"""Rounded card container and a statistic card."""
from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFrame, QGraphicsDropShadowEffect, QLabel, QVBoxLayout, QWidget


class Card(QFrame):
    """A rounded panel with a subtle border and shadow (styled in theme.py)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(16)
        shadow.setOffset(0, 2)
        shadow.setColor(QColor(0, 0, 0, 28))
        self.setGraphicsEffect(shadow)


class StatCard(Card):
    """A title, a big value and a small caption."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(4)
        self._title = QLabel(title)
        self._title.setObjectName("StatTitle")
        self._value = QLabel("–")
        self._value.setObjectName("StatValue")
        self._caption = QLabel("")
        self._caption.setObjectName("Muted")
        self._caption.setWordWrap(True)
        for widget in (self._title, self._value, self._caption):
            layout.addWidget(widget)

    def set_value(self, value: str, caption: str = "") -> None:
        self._value.setText(value)
        self._caption.setText(caption)