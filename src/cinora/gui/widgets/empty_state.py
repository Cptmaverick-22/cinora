"""Rich unclipped EmptyState widget with exact QFontMetrics wrap height calculation.

Eliminates vertical text clipping on Duplicates, Organiser, History, and
Settings > Custom Rules at every Windows DPI scaling level (100%–200%).
"""
from __future__ import annotations

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..icons import render_pixmap
from ..theme import ThemePalette, get_palette

_DESC_MAX_W = 500
_FOOTNOTE_MAX_W = 540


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
        self.setMinimumHeight(200 if compact else 280)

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
        self._title.setMinimumHeight(26)
        self._title.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        root.addWidget(self._title, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addSpacing(8)

        self._desc = QLabel(description)
        self._desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._desc.setWordWrap(True)
        self._desc.setMaximumWidth(_DESC_MAX_W)
        self._desc.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        root.addWidget(self._desc, 0, Qt.AlignmentFlag.AlignHCenter)

        self._footnote: QLabel | None = None
        if footnote:
            root.addSpacing(12)
            self._footnote = QLabel(footnote)
            self._footnote.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._footnote.setWordWrap(True)
            self._footnote.setMaximumWidth(_FOOTNOTE_MAX_W)
            self._footnote.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            root.addWidget(self._footnote, 0, Qt.AlignmentFlag.AlignHCenter)

        self.action_button: QPushButton | None = None
        if action_label:
            root.addSpacing(18)
            self.action_button = QPushButton(action_label)
            self.action_button.setObjectName("PrimaryButton")
            self.action_button.setCursor(Qt.CursorShape.PointingHandCursor)
            root.addWidget(self.action_button, 0, Qt.AlignmentFlag.AlignHCenter)

        root.addStretch(1)
        self.apply_palette(self._palette)

    def _wrapped_height(self, label: QLabel, max_w: int, pad: int = 12) -> int:
        avail_w = max(240, min(max_w, self.width() - 64 if self.width() > 300 else max_w))
        fm = QFontMetrics(label.font())
        rect = fm.boundingRect(QRect(0, 0, avail_w, 4000), Qt.TextFlag.TextWordWrap, label.text())
        return max(fm.lineSpacing() + pad, rect.height() + pad)

    def _sync_wrapped_heights(self) -> None:
        self._title.ensurePolished()
        t_fm = QFontMetrics(self._title.font())
        self._title.setFixedHeight(max(26, t_fm.height() + 6))

        self._desc.ensurePolished()
        avail_desc = max(240, min(_DESC_MAX_W, self.width() - 64 if self.width() > 300 else _DESC_MAX_W))
        self._desc.setFixedWidth(avail_desc)
        self._desc.setFixedHeight(self._wrapped_height(self._desc, _DESC_MAX_W, pad=14))

        if self._footnote is not None:
            self._footnote.ensurePolished()
            avail_foot = max(240, min(_FOOTNOTE_MAX_W, self.width() - 64 if self.width() > 300 else _FOOTNOTE_MAX_W))
            self._footnote.setFixedWidth(avail_foot)
            self._footnote.setFixedHeight(self._wrapped_height(self._footnote, _FOOTNOTE_MAX_W, pad=12))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._sync_wrapped_heights()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._sync_wrapped_heights()

    def set_content(self, title: str, description: str, footnote: str | None = None) -> None:
        self._title.setText(title)
        self._desc.setText(description)
        if footnote is not None and self._footnote is not None:
            self._footnote.setText(footnote)
        self._sync_wrapped_heights()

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
        self._sync_wrapped_heights()
