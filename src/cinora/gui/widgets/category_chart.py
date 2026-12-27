"""Harmonized Category Distribution chart widget with smooth staggered bar animations."""
from __future__ import annotations

from dataclasses import dataclass
from typing import List

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
)
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..icons import get_category_pixmap
from ..theme import ANIM_CHART_MS, ThemePalette, get_category_color, get_palette


@dataclass(frozen=True)
class CategoryBarData:
    name: str
    count: int
    size_text: str
    percentage: int


class _AnimatedBar(QWidget):
    def __init__(self, ratio: float, color: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._target = max(0.02, min(1.0, ratio))
        self._progress = 0.0
        self._color = color
        self._track = "#EDF1F7"
        self.setFixedHeight(8)
        self.setMinimumWidth(80)

        self._anim = QPropertyAnimation(self, b"barProgress", self)
        self._anim.setDuration(ANIM_CHART_MS)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_prog(self) -> float:
        return self._progress

    def _set_prog(self, val: float) -> None:
        self._progress = val
        self.update()

    barProgress = Property(float, _get_prog, _set_prog)  # noqa: N815

    def start(self, *, animate: bool = True) -> None:
        self._anim.stop()
        if animate and self.isVisible():
            self._anim.setStartValue(0.0)
            self._anim.setEndValue(self._target)
            self._anim.start()
        else:
            self._progress = self._target
            self.update()

    def stop(self) -> None:
        self._anim.stop()

    def set_colors(self, fill: str, track: str) -> None:
        self._color = fill
        self._track = track
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        w = float(self.width())
        h = float(self.height())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self._track))
        painter.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)

        fw = max(h, w * self._progress) if self._progress > 0 else 0.0
        if fw > 0:
            painter.setBrush(QColor(self._color))
            painter.drawRoundedRect(QRectF(0, 0, fw, h), h / 2, h / 2)
        painter.end()


class CategoryChart(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette: ThemePalette = get_palette("light")
        self._items: List[CategoryBarData] = []
        self._bars: List[tuple[str, QLabel, QLabel, _AnimatedBar, QLabel]] = []
        self._timers: List[QTimer] = []
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(12)

    def stop_animations(self) -> None:
        for timer in self._timers:
            timer.stop()
            timer.deleteLater()
        self._timers.clear()
        for _, _, _, bar, _ in self._bars:
            bar.stop()

    def set_data(self, items: List[CategoryBarData], *, animate: bool = True) -> None:
        self.stop_animations()
        self._items = items
        while self._layout.count():
            child = self._layout.takeAt(0)
            if child.widget() is not None:
                child.widget().deleteLater()
        self._bars.clear()

        if not items:
            empty = QLabel("No files to show yet.")
            empty.setObjectName("MutedText")
            self._layout.addWidget(empty)
            return

        max_pct = max(1, max(i.percentage for i in items))

        for idx, item in enumerate(items):
            row = QWidget()
            hl = QHBoxLayout(row)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(12)

            icon_lbl = QLabel()
            icon_lbl.setFixedSize(16, 16)

            name_lbl = QLabel(item.name)
            name_lbl.setFixedWidth(122)

            bar = _AnimatedBar(
                item.percentage / max_pct,
                get_category_color(item.name, self._palette.is_dark),
            )
            bar.setToolTip(f"{item.name}: {item.count} files · {item.size_text} · {item.percentage}%")

            meta_lbl = QLabel(f"{item.count:>3d}  ·  {item.size_text:>9s}  ·  {item.percentage:>2d}%")
            meta_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            meta_lbl.setMinimumWidth(164)

            hl.addWidget(icon_lbl)
            hl.addWidget(name_lbl)
            hl.addWidget(bar, 1)
            hl.addWidget(meta_lbl)

            self._layout.addWidget(row)
            self._bars.append((item.name, icon_lbl, name_lbl, bar, meta_lbl))

            if animate and self.isVisible():
                timer = QTimer(self)
                timer.setSingleShot(True)
                timer.timeout.connect(lambda b=bar: b.start(animate=True))
                timer.start(idx * 30)
                self._timers.append(timer)
            else:
                bar.start(animate=False)

        self.apply_palette(self._palette)

    def apply_palette(self, p: ThemePalette) -> None:
        self._palette = p
        track = "#EDF1F7" if not p.is_dark else "#1E293B"
        for name, icon_lbl, name_lbl, bar, meta_lbl in self._bars:
            color = get_category_color(name, p.is_dark)
            icon_lbl.setPixmap(get_category_pixmap(name, color, size=15))
            name_lbl.setStyleSheet(f"font-size: 13px; font-weight: 500; color: {p.text_primary};")
            meta_lbl.setStyleSheet(
                f'font-family: "Cascadia Mono", "Consolas", monospace; '
                f"font-size: 12px; color: {p.text_muted};"
            )
            bar.set_colors(color, track)
