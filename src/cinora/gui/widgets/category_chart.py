"""Horizontal bars showing how many files each category holds."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtWidgets import QGridLayout, QLabel, QProgressBar, QWidget

from cinora.gui.theme import category_icon
from cinora.services.statistics import CategoryStat
from cinora.utils.formatting import format_size


class CategoryChart(QWidget):
    """Rebuilt from data each time; only categories with files are shown."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(12)
        self._grid.setVerticalSpacing(8)
        self._grid.setColumnStretch(1, 1)
        self._anims: list[QPropertyAnimation] = []
        self.set_data({})

    def _clear(self) -> None:
        for anim in self._anims:
            anim.stop()
        self._anims.clear()
        while (item := self._grid.takeAt(0)) is not None:
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def set_data(self, data: dict[str, CategoryStat]) -> None:
        self._clear()
        rows = sorted(
            ((n, s) for n, s in data.items() if s.count > 0),
            key=lambda row: row[1].count,
            reverse=True,
        )
        if not rows:
            empty = QLabel("No files to show yet.")
            empty.setObjectName("Muted")
            self._grid.addWidget(empty, 0, 0, 1, 3)
            return
        top = max(stat.count for _, stat in rows)
        for i, (name, stat) in enumerate(rows):
            label = QLabel(f"{category_icon(name)}  {name}")
            label.setMinimumHeight(22)
            bar = QProgressBar()
            bar.setRange(0, top)
            bar.setValue(0)
            bar.setTextVisible(False)
            bar.setFixedHeight(8)

            anim = QPropertyAnimation(bar, b"value", self)
            anim.setDuration(220)
            anim.setStartValue(0)
            anim.setEndValue(stat.count)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.start()
            self._anims.append(anim)

            unit = "file" if stat.count == 1 else "files"
            detail = QLabel(f"{stat.count} {unit} · {format_size(stat.size)}")
            detail.setObjectName("Muted")
            detail.setMinimumHeight(22)
            self._grid.addWidget(label, i, 0)
            self._grid.addWidget(bar, i, 1, Qt.AlignmentFlag.AlignVCenter)
            self._grid.addWidget(detail, i, 2)
