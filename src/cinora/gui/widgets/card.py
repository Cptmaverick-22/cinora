"""Single-elevation hairline Card container painted cleanly without QSS border bleed."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QVBoxLayout, QWidget

from ..theme import RADIUS_CARD, ThemePalette, get_palette


class Card(QWidget):
    """Flat surface container with crisp 1px rounded hairline border."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        padding: tuple[int, int, int, int] = (20, 18, 20, 18),
        radius: int = RADIUS_CARD,
        subtle: bool = False,
    ) -> None:
        super().__init__(parent)
        self._palette: ThemePalette = get_palette("light")
        self._radius = radius
        self._subtle = subtle
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(*padding)
        self._layout.setSpacing(12)

    def content_layout(self) -> QVBoxLayout:
        return self._layout

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        p = self._palette
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, self._radius, self._radius)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        fill = QColor(p.surface_subtle if self._subtle else p.surface)
        painter.fillPath(path, fill)
        painter.setPen(QPen(QColor(p.border), 1.0))
        painter.drawPath(path)
        painter.end()
