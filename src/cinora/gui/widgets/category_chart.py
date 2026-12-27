"""Animated horizontal category distribution chart with SVG icons & % share."""
from __future__ import annotations

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from cinora.gui.icons import category_accent, category_icon_name, icon_pixmap
from cinora.gui.theme import tokens_for
from cinora.gui.widgets.animations import DURATION_STAGGER
from cinora.gui.widgets.loading import ShimmerSkeleton, SmoothProgressBar
from cinora.services.statistics import CategoryStat
from cinora.utils.formatting import format_size


class CategoryChart(QWidget):
    """Animated category bars with vector icons, % share and skeleton loading."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = "auto"
        self._data: dict[str, CategoryStat] = {}
        self._stagger_timers: list[QTimer] = []
        self._bars: list[SmoothProgressBar] = []

        self._content = QWidget()
        self._grid = QGridLayout(self._content)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(12)
        self._grid.setVerticalSpacing(9)
        self._grid.setColumnStretch(1, 1)

        self._skeleton = ShimmerSkeleton(mode="chart", rows=5, height=145)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._content)
        self._stack.addWidget(self._skeleton)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._stack)
        self.set_data({})

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self._skeleton.set_theme(theme)
        for bar in self._bars:
            bar.set_theme(theme)
        if self._data:
            self.set_data(self._data, animate=False)

    def set_loading(self, loading: bool) -> None:
        if loading:
            self._stop_timers()
            self._stack.setCurrentIndex(1)
        else:
            self._stack.setCurrentIndex(0)

    def _stop_timers(self) -> None:
        for timer in self._stagger_timers:
            timer.stop()
            timer.deleteLater()
        self._stagger_timers.clear()

    def _clear(self) -> None:
        self._stop_timers()
        for bar in self._bars:
            bar.stop()
        self._bars.clear()
        while (item := self._grid.takeAt(0)) is not None:
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def stop_animations(self) -> None:
        self._stop_timers()
        self._skeleton.stop()
        for bar in self._bars:
            bar.stop()

    def set_data(self, data: dict[str, CategoryStat], *, animate: bool = True) -> None:
        self._data = dict(data)
        self._clear()
        self._stack.setCurrentIndex(0)

        rows = sorted(
            ((n, s) for n, s in data.items() if s.count > 0),
            key=lambda row: (row[1].count, row[1].size),
            reverse=True,
        )
        if not rows:
            empty = QLabel("No files to show yet.")
            empty.setObjectName("Muted")
            self._grid.addWidget(empty, 0, 0, 1, 3)
            return

        t = tokens_for(self._theme)
        top = max(stat.count for _, stat in rows)
        total = max(1, sum(stat.count for _, stat in rows))

        for i, (name, stat) in enumerate(rows):
            accent = category_accent(name, t["primary"])
            pct = (stat.count / total) * 100.0
            unit = "file" if stat.count == 1 else "files"
            tooltip = f"{name}: {stat.count} {unit} ({pct:.1f}%) · {format_size(stat.size)}"

            lbl_box = QWidget()
            lbl_box.setToolTip(tooltip)
            lbl_row = QHBoxLayout(lbl_box)
            lbl_row.setContentsMargins(0, 0, 0, 0)
            lbl_row.setSpacing(8)
            icon_lbl = QLabel()
            icon_lbl.setFixedSize(22, 22)
            icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon_lbl.setPixmap(icon_pixmap(category_icon_name(name), accent, size=14))
            icon_lbl.setStyleSheet(f"background: {t['track']}; border-radius: 6px;")
            name_lbl = QLabel(name)
            name_lbl.setMinimumWidth(98)
            lbl_row.addWidget(icon_lbl)
            lbl_row.addWidget(name_lbl)

            bar = SmoothProgressBar(height=8, accent=accent)
            bar.set_theme(self._theme)
            bar.setToolTip(tooltip)
            bar.setRange(0, top)
            self._bars.append(bar)

            if animate and self.isVisible():
                bar.setValue(0, animate=False)
                timer = QTimer(self)
                timer.setSingleShot(True)
                timer.timeout.connect(lambda b=bar, v=stat.count: b.setValue(v, animate=True))
                timer.start(i * DURATION_STAGGER)
                self._stagger_timers.append(timer)
            else:
                bar.setValue(stat.count, animate=False)

            detail = QLabel(f"{stat.count} · {format_size(stat.size)}  ({pct:.0f}%)")
            detail.setObjectName("Muted")
            detail.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            detail.setMinimumWidth(116)
            detail.setToolTip(tooltip)

            self._grid.addWidget(lbl_box, i, 0, Qt.AlignmentFlag.AlignVCenter)
            self._grid.addWidget(bar, i, 1, Qt.AlignmentFlag.AlignVCenter)
            self._grid.addWidget(detail, i, 2, Qt.AlignmentFlag.AlignVCenter)
