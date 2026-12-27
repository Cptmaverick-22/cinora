"""Rich unclipped EmptyState widget.

Uses explicit top/bottom stretches, word-wrap, generous vertical margins, and
safe minimum heights so wrapped descriptions and titles never clip on
Organiser, Duplicates, History, or Settings > Custom Rules.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..icons import render_pixmap
from ..theme import ThemePalette, get_palette


class EmptyState(QWidget):
    def __init__(
        self,
        icon_name: str,
        title: str,
        description: str,
        *,
        footnote: str = "",
        action_label: str = "",
        compact: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._palette: ThemePalette = get_palette("light")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)

        pad_v = 28 if compact else 48
        self.setMinimumHeight(190 if compact else 260)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, pad_v, 24, pad_v)
        root.setSpacing(0)
        root.addStretch(1)

        self._icon_box = QLabel()
        self._icon_box.setFixedSize(48, 48)
        self._icon_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self._icon_box, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addSpacing(14)

        self._title = QLabel(title)
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title.setWordWrap(False)
        self._title.setMinimumHeight(24)
        self._title.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        root.addWidget(self._title, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addSpacing(6)

        self._desc = QLabel(description)
        self._desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._desc.setWordWrap(True)
        self._desc.setMaximumWidth(460)
        self._desc.setMinimumHeight(38)
        self._desc.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        root.addWidget(self._desc, 0, Qt.AlignmentFlag.AlignHCenter)

        self._footnote: QLabel | None = None
        if footnote:
            root.addSpacing(10)
            self._footnote = QLabel(footnote)
            self._footnote.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._footnote.setWordWrap(True)
            self._footnote.setMaximumWidth(460)
            self._footnote.setMinimumHeight(20)
            self._footnote.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
            root.addWidget(self._footnote, 0, Qt.AlignmentFlag.AlignHCenter)

        self.action_button: QPushButton | None = None
        if action_label:
            root.addSpacing(16)
            self.action_button = QPushButton(action_label)
            self.action_button.setObjectName("PrimaryButton")
            self.action_button.setCursor(Qt.CursorShape.PointingHandCursor)
            root.addWidget(self.action_button, 0, Qt.AlignmentFlag.AlignHCenter)

        root.addStretch(1)
        self.apply_palette(self._palette)

    def set_content(self, title: str, description: str, footnote: str | None = None) -> None:
        self._title.setText(title)
        self._desc.setText(description)
        if footnote is not None and self._footnote is not None:
            self._footnote.setText(footnote)

    def apply_palette(self, p: ThemePalette) -> None:
        self._palette = p
        self._icon_box.setPixmap(render_pixmap(self._icon_name, p.accent, size=22))
        self._icon_box.setStyleSheet(
            f"background-color: {p.accent_soft}; border-radius: 12px;"
        )
        self._title.setStyleSheet(
            f"font-size: 15px; font-weight: 600; color: {p.text_primary};"
        )
        self._desc.setStyleSheet(
            f"font-size: 13px; color: {p.text_muted};"
        )
        if self._footnote is not None:
            self._footnote.setStyleSheet(
                f"font-size: 12px; color: {p.success}; font-weight: 500;"
            )
