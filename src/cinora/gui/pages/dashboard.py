"""Dashboard page: real statistics for the selected folder and recent history."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from cinora.context import AppContext
from cinora.database.repositories import OperationMode
from cinora.gui.widgets.category_chart import CategoryChart
from cinora.gui.widgets.stat_card import Card, StatCard
from cinora.services.history_manager import SessionSummary
from cinora.services.statistics import FolderStats
from cinora.utils.formatting import format_local_time, format_size
from cinora.workers.base import TaskRunner
from cinora.workers.scan_worker import StatsWorker

log = logging.getLogger(__name__)


def describe_session(summary: SessionSummary) -> str:
    """One line such as '13 Dec 2026, 14:05 · Manual · Completed · 11 moved'."""
    op, counts = summary.operation, summary.counts
    moved = counts.get("COMPLETED", 0) + counts.get("UNDONE", 0) + counts.get("UNDO_PENDING", 0)
    parts = [format_local_time(op.started_at),
             "Manual" if op.mode is OperationMode.MANUAL else "Automatic",
             op.status.value.capitalize(), f"{moved} moved"]
    if counts.get("FAILED"):
        parts.append(f"{counts['FAILED']} failed")
    if counts.get("UNDONE"):
        parts.append(f"{counts['UNDONE']} undone")
    return " · ".join(parts)


class DashboardPage(QWidget):
    """Shows totals, category distribution, last session and recent activity."""

    monitoring_toggle_requested = Signal()

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._runner = TaskRunner(self)
        self._refresh_again = False

        title = QLabel("Dashboard")
        title.setObjectName("PageTitle")
        self._folder = QLabel()
        self._folder.setObjectName("Muted")
        self._folder.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._refresh_button = QPushButton("Refresh")
        self._refresh_button.setObjectName("Secondary")
        self._refresh_button.clicked.connect(self.refresh)
        self._banner = QLabel()
        self._banner.setObjectName("Banner")
        self._banner.setWordWrap(True)
        self._banner.hide()

        heading = QVBoxLayout()
        heading.setSpacing(2)
        heading.addWidget(title)
        heading.addWidget(self._folder)
        top = QHBoxLayout()
        top.addLayout(heading, 1)
        top.addWidget(self._refresh_button, 0, Qt.AlignmentFlag.AlignTop)

        self._files = StatCard("Total files")
        self._storage = StatCard("Storage used")
        self._waiting = StatCard("Waiting to be organised")
        self._monitor = StatCard("Automatic monitoring")
        self._monitor_btn = QPushButton("Enable")
        self._monitor_btn.setObjectName("CompactSecondary")
        self._monitor_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._monitor_btn.clicked.connect(self.monitoring_toggle_requested)
        self._monitor.layout().addWidget(self._monitor_btn, 0, Qt.AlignmentFlag.AlignLeft)
        self.set_monitoring_status("Off")
        cards = QGridLayout()
        cards.setSpacing(14)
        for column, card in enumerate((self._files, self._storage, self._waiting, self._monitor)):
            cards.addWidget(card, 0, column)
            cards.setColumnStretch(column, 1)

        self._chart = CategoryChart()
        chart_card = Card()
        chart_layout = QVBoxLayout(chart_card)
        chart_layout.setContentsMargins(18, 16, 18, 16)
        chart_title = QLabel("Category distribution")
        chart_title.setObjectName("CardTitle")
        chart_layout.addWidget(chart_title)
        chart_layout.addWidget(self._chart)
        chart_layout.addStretch(1)

        self._last = QLabel()
        self._last.setWordWrap(True)
        last_card = Card()
        last_layout = QVBoxLayout(last_card)
        last_layout.setContentsMargins(18, 16, 18, 16)
        last_title = QLabel("Last organisation session")
        last_title.setObjectName("CardTitle")
        last_layout.addWidget(last_title)
        last_layout.addWidget(self._last)
        last_layout.addStretch(1)

        middle = QHBoxLayout()
        middle.setSpacing(14)
        middle.addWidget(chart_card, 3)
        middle.addWidget(last_card, 2)

        self._activity = QListWidget()
        self._activity.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self._activity.setMinimumHeight(120)
        activity_card = Card()
        activity_card.setMinimumHeight(180)
        activity_layout = QVBoxLayout(activity_card)
        activity_layout.setContentsMargins(18, 16, 18, 16)
        activity_title = QLabel("Recent activity")
        activity_title.setObjectName("CardTitle")
        activity_layout.addWidget(activity_title)
        activity_layout.addWidget(self._activity, 1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        body.setObjectName("TabBody")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(2, 4, 8, 6)
        body_layout.setSpacing(14)
        body_layout.addLayout(cards)
        body_layout.addLayout(middle)
        body_layout.addWidget(activity_card, 1)
        scroll.setWidget(body)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)
        layout.addLayout(top)
        layout.addWidget(self._banner)
        layout.addWidget(scroll, 1)
        self._update_folder_label()
        self._load_history()

    def set_monitoring_status(self, status: str) -> None:
        """Update the monitoring StatCard and quick-toggle button."""
        if status == "Active":
            self._monitor.set_value("Active", "Watching folder for new files.")
            self._monitor_btn.setText("Pause")
        elif status == "Paused":
            self._monitor.set_value("Paused", "Watching is paused.")
            self._monitor_btn.setText("Resume")
        else:
            self._monitor.set_value("Off", "New downloads stay untouched until you enable it.")
            self._monitor_btn.setText("Enable")

    def _update_folder_label(self) -> None:
        self._folder.setText(f"Folder: {self._ctx.root}")

    def folder_changed(self) -> None:
        """Call after the selected folder changes."""
        self._update_folder_label()
        self.refresh()

    @Slot()
    def refresh(self) -> None:
        """Recompute statistics in the background and reload history."""
        self._load_history()
        if self._runner.running:
            self._refresh_again = True
            return
        self._refresh_button.setEnabled(False)
        self._runner.start(StatsWorker(self._ctx.root, self._ctx.classifier),
                           self._on_stats, self._on_stats_error)

    @Slot(object)
    def _on_stats(self, stats: FolderStats) -> None:
        self._banner.hide()
        self._files.set_value(f"{stats.total_files:,}",
                              f"{stats.organised_files:,} sorted into folders")
        self._storage.set_value(format_size(stats.total_bytes))
        self._waiting.set_value(f"{stats.loose_files:,}", format_size(stats.loose_bytes))
        self._chart.set_data(stats.categories)
        self._finish_refresh()

    @Slot(str)
    def _on_stats_error(self, message: str) -> None:
        self._banner.setText(message)
        self._banner.show()
        for card in (self._files, self._storage, self._waiting):
            card.set_value("–")
        self._chart.set_data({})
        self._finish_refresh()

    def _finish_refresh(self) -> None:
        self._refresh_button.setEnabled(True)
        if self._refresh_again:
            self._refresh_again = False
            self.refresh()

    def _load_history(self) -> None:
        try:
            sessions = self._ctx.history.list_sessions(limit=8)
        except Exception:  # noqa: BLE001 - dashboard must still open
            log.exception("Could not load history")
            self._last.setText("History could not be loaded. See the log file.")
            return
        self._activity.clear()
        if not sessions:
            self._last.setText("No organisation sessions yet.")
            self._activity.addItem("Nothing has been organised yet.")
            return
        self._last.setText(describe_session(sessions[0]))
        for summary in sessions:
            self._activity.addItem(describe_session(summary))

    def shutdown(self) -> None:
        """Stop background work (window closing)."""
        self._runner.shutdown()