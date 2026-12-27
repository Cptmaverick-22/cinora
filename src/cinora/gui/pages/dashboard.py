"""Dashboard page: animated KPIs, skeleton loaders, category chart & recent activity."""
from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from cinora.context import AppContext
from cinora.database.repositories import OperationMode, OperationStatus
from cinora.gui.icons import get_icon, icon_pixmap
from cinora.gui.theme import tokens_for
from cinora.gui.widgets.animations import ToastBanner
from cinora.gui.widgets.badges import StatusBadge
from cinora.gui.widgets.category_chart import CategoryChart
from cinora.gui.widgets.empty_state import EmptyStateWidget
from cinora.gui.widgets.loading import ShimmerSkeleton, SpinnerWidget
from cinora.gui.widgets.stat_card import Card, StatCard
from cinora.services.history_manager import SessionSummary
from cinora.services.statistics import FolderStats
from cinora.utils.formatting import format_local_time, format_size
from cinora.workers.base import TaskRunner
from cinora.workers.scan_worker import StatsWorker

log = logging.getLogger(__name__)


def _open_folder(path: Path) -> None:
    if sys.platform == "win32" and path.exists():
        subprocess.Popen(["explorer", str(path)])
        return
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def describe_session(summary: SessionSummary) -> str:
    """One line such as '13 Dec 2026, 14:05 · Manual · Completed · 11 moved'."""
    op, counts = summary.operation, summary.counts
    moved = counts.get("COMPLETED", 0) + counts.get("UNDONE", 0) + counts.get("UNDO_PENDING", 0)
    parts = [
        format_local_time(op.started_at),
        "Manual" if op.mode is OperationMode.MANUAL else "Automatic",
        op.status.value.capitalize(),
        f"{moved} moved",
    ]
    if counts.get("FAILED"):
        parts.append(f"{counts['FAILED']} failed")
    if counts.get("UNDONE"):
        parts.append(f"{counts['UNDONE']} undone")
    return " · ".join(parts)


def session_badge_variant(status: OperationStatus) -> str:
    if status is OperationStatus.COMPLETED:
        return "success"
    if status in (OperationStatus.PARTIAL, OperationStatus.CANCELLED, OperationStatus.INTERRUPTED):
        return "warning"
    if status is OperationStatus.FAILED:
        return "danger"
    return "info"


class _ActivityRow(QWidget):
    """Structured activity row with mode icon, timestamp, summary and status pill."""

    def __init__(self, summary: SessionSummary, theme: str) -> None:
        super().__init__()
        op, counts = summary.operation, summary.counts
        t = tokens_for(theme)
        is_manual = op.mode is OperationMode.MANUAL
        moved = counts.get("COMPLETED", 0) + counts.get("UNDONE", 0) + counts.get("UNDO_PENDING", 0)
        failed = counts.get("FAILED", 0)
        undone = counts.get("UNDONE", 0)

        icon_lbl = QLabel()
        icon_lbl.setFixedSize(30, 30)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setStyleSheet(
            f"background: {t['primary_soft'] if is_manual else t['info_bg']}; border-radius: 8px;"
        )
        icon_lbl.setPixmap(
            icon_pixmap("user" if is_manual else "bot", t["primary"] if is_manual else t["info"], size=15)
        )

        title = QLabel(f"{'Manual' if is_manual else 'Automatic'} organisation")
        title.setStyleSheet(f"font-weight: 600; color: {t['text']};")

        detail_parts = [format_local_time(op.started_at), f"{moved} moved"]
        if failed:
            detail_parts.append(f"{failed} failed")
        if undone:
            detail_parts.append(f"{undone} undone")
        subtitle = QLabel(" · ".join(detail_parts))
        subtitle.setStyleSheet(f"color: {t['muted']}; font-size: 8.6pt;")

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)
        text_col.addWidget(title)
        text_col.addWidget(subtitle)

        badge = StatusBadge(op.status.value.capitalize(), variant=session_badge_variant(op.status))
        badge.set_theme(theme)

        row = QHBoxLayout(self)
        row.setContentsMargins(8, 6, 8, 6)
        row.setSpacing(12)
        row.addWidget(icon_lbl)
        row.addLayout(text_col, 1)
        row.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)


class DashboardPage(QWidget):
    """Shows totals, category distribution, last session and recent activity."""

    monitoring_toggle_requested = Signal()
    navigate_requested = Signal(int)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._theme = "auto"
        self._runner = TaskRunner(self)
        self._refresh_again = False
        self._stats_dirty = True
        self._has_loaded_once = False
        self._last_sessions: list[SessionSummary] = []

        title = QLabel("Dashboard")
        title.setObjectName("PageTitle")

        self._folder = QLabel()
        self._folder.setObjectName("FolderChip")
        self._folder.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._open_folder_btn = QPushButton()
        self._open_folder_btn.setObjectName("IconBtn")
        self._open_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._open_folder_btn.setToolTip("Open folder in Explorer")
        self._open_folder_btn.clicked.connect(lambda: _open_folder(self._ctx.root))

        folder_row = QHBoxLayout()
        folder_row.setSpacing(6)
        folder_row.addWidget(self._folder)
        folder_row.addWidget(self._open_folder_btn)
        folder_row.addStretch(1)

        self._spinner = SpinnerWidget(16)
        self._spinner.hide()

        self._refresh_button = QPushButton("Refresh")
        self._refresh_button.setObjectName("Secondary")
        self._refresh_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_button.clicked.connect(self.refresh)

        self._organise_cta = QPushButton("Organise Folder")
        self._organise_cta.setCursor(Qt.CursorShape.PointingHandCursor)
        self._organise_cta.clicked.connect(lambda: self.navigate_requested.emit(1))

        heading = QVBoxLayout()
        heading.setSpacing(5)
        heading.addWidget(title)
        heading.addLayout(folder_row)

        actions_row = QHBoxLayout()
        actions_row.setSpacing(8)
        actions_row.addWidget(self._spinner, 0, Qt.AlignmentFlag.AlignVCenter)
        actions_row.addWidget(self._refresh_button)
        actions_row.addWidget(self._organise_cta)

        top = QHBoxLayout()
        top.addLayout(heading, 1)
        top.addLayout(actions_row)

        self._banner = ToastBanner()

        self._files = StatCard("Total files", icon_name="layers", accent_key="primary")
        self._storage = StatCard("Storage used", icon_name="hard_drive", accent_key="info")
        self._waiting = StatCard("Waiting to organise", icon_name="sparkles", accent_key="warning")
        self._monitor = StatCard("Automatic monitoring", icon_name="activity", accent_key="success")
        self._monitor_badge = StatusBadge("Off", variant="neutral", dot=True, pulsing=False)
        self._monitor_btn = QPushButton("Enable")
        self._monitor_btn.setObjectName("CompactSecondary")
        self._monitor_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._monitor_btn.clicked.connect(self.monitoring_toggle_requested)
        self._monitor.add_footer_widget(self._monitor_badge)
        self._monitor.add_footer_widget(self._monitor_btn)
        self.set_monitoring_status("Off")

        self._cards = (self._files, self._storage, self._waiting, self._monitor)
        cards_grid = QGridLayout()
        cards_grid.setSpacing(14)
        for column, card in enumerate(self._cards):
            cards_grid.addWidget(card, 0, column)
            cards_grid.setColumnStretch(column, 1)

        self._chart = CategoryChart()
        self._chart_card = Card()
        chart_layout = QVBoxLayout(self._chart_card)
        chart_layout.setContentsMargins(20, 16, 20, 16)
        chart_layout.setSpacing(12)
        chart_title = QLabel("Category distribution")
        chart_title.setObjectName("CardTitle")
        chart_layout.addWidget(chart_title)
        chart_layout.addWidget(self._chart)
        chart_layout.addStretch(1)

        self._last_badge = StatusBadge("Idle", variant="neutral")
        self._last = QLabel()
        self._last.setObjectName("Secondary")
        self._last.setWordWrap(True)
        self._last_meta = QLabel("")
        self._last_meta.setObjectName("Muted")
        self._last_meta.setWordWrap(True)
        self._view_history_btn = QPushButton("View History")
        self._view_history_btn.setObjectName("LinkBtn")
        self._view_history_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._view_history_btn.clicked.connect(lambda: self.navigate_requested.emit(3))

        self._last_card = Card()
        last_layout = QVBoxLayout(self._last_card)
        last_layout.setContentsMargins(20, 16, 20, 16)
        last_layout.setSpacing(10)
        last_header = QHBoxLayout()
        last_title = QLabel("Last session")
        last_title.setObjectName("CardTitle")
        last_header.addWidget(last_title)
        last_header.addStretch(1)
        last_header.addWidget(self._last_badge)
        last_layout.addLayout(last_header)
        last_layout.addWidget(self._last)
        last_layout.addWidget(self._last_meta)
        last_layout.addStretch(1)
        last_layout.addWidget(self._view_history_btn, 0, Qt.AlignmentFlag.AlignLeft)

        middle = QHBoxLayout()
        middle.setSpacing(14)
        middle.addWidget(self._chart_card, 3)
        middle.addWidget(self._last_card, 2)

        self._activity = QListWidget()
        self._activity.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self._activity.setMinimumHeight(140)
        self._activity.setSpacing(2)
        self._activity_skeleton = ShimmerSkeleton(mode="rows", rows=4, height=160)
        self._activity_empty = EmptyStateWidget(
            "history",
            "No activity yet",
            "Run the Organiser or enable Automatic Monitoring to see your history here.",
            cta_text="Open Organiser",
            cta_icon="organiser",
        )
        self._activity_empty.action_clicked.connect(lambda: self.navigate_requested.emit(1))

        self._activity_stack = QStackedWidget()
        self._activity_stack.addWidget(self._activity_empty)
        self._activity_stack.addWidget(self._activity)
        self._activity_stack.addWidget(self._activity_skeleton)

        self._activity_card = Card()
        self._activity_card.setMinimumHeight(210)
        activity_layout = QVBoxLayout(self._activity_card)
        activity_layout.setContentsMargins(20, 16, 20, 16)
        activity_layout.setSpacing(10)
        activity_title = QLabel("Recent activity")
        activity_title.setObjectName("CardTitle")
        activity_layout.addWidget(activity_title)
        activity_layout.addWidget(self._activity_stack, 1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        body.setObjectName("TabBody")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(2, 2, 8, 6)
        body_layout.setSpacing(14)
        body_layout.addLayout(cards_grid)
        body_layout.addLayout(middle)
        body_layout.addWidget(self._activity_card, 1)
        scroll.setWidget(body)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(14)
        layout.addLayout(top)
        layout.addWidget(self._banner)
        layout.addWidget(scroll, 1)

        self._update_folder_label()
        self._apply_icons()
        self._load_history()

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        for card in self._cards:
            card.set_theme(theme)
        self._chart_card.set_theme(theme)
        self._last_card.set_theme(theme)
        self._activity_card.set_theme(theme)
        self._chart.set_theme(theme)
        self._banner.set_theme(theme)
        self._spinner.set_theme(theme)
        self._monitor_badge.set_theme(theme)
        self._last_badge.set_theme(theme)
        self._activity_skeleton.set_theme(theme)
        self._activity_empty.set_theme(theme)
        self._apply_icons()
        if self._last_sessions:
            self._render_sessions(self._last_sessions)

    def _apply_icons(self) -> None:
        t = tokens_for(self._theme)
        self._open_folder_btn.setIcon(get_icon("folder_open", t["text_secondary"], size=15))
        self._refresh_button.setIcon(get_icon("refresh", t["text_secondary"], size=14))
        self._organise_cta.setIcon(get_icon("sparkles", "#FFFFFF", size=14))

    def set_monitoring_status(self, status: str) -> None:
        """Update the monitoring StatCard, pulsing status pill and toggle button."""
        if status == "Active":
            self._monitor.set_accent("success")
            self._monitor.set_value("Active", "Watching folder for new downloads.")
            self._monitor_badge.set_status("Live", variant="success", dot=True, pulsing=True)
            self._monitor_btn.setText("Pause")
        elif status == "Paused":
            self._monitor.set_accent("warning")
            self._monitor.set_value("Paused", "Watching is temporarily paused.")
            self._monitor_badge.set_status("Paused", variant="warning", dot=True, pulsing=False)
            self._monitor_btn.setText("Resume")
        else:
            self._monitor.set_accent("primary")
            self._monitor.set_value("Off", "New downloads stay untouched until enabled.")
            self._monitor_badge.set_status("Off", variant="neutral", dot=True, pulsing=False)
            self._monitor_btn.setText("Enable")

    def _update_folder_label(self) -> None:
        self._folder.setText(str(self._ctx.root))

    def mark_dirty(self) -> None:
        """Flag cached dashboard metrics stale so the next visit refreshes smoothly."""
        self._stats_dirty = True

    def ensure_fresh(self) -> None:
        """Refresh only when stale or never loaded (instant page switches)."""
        if self._stats_dirty or not self._has_loaded_once:
            self.refresh()
        else:
            self._load_history()

    def folder_changed(self) -> None:
        """Call after the selected folder changes."""
        self._update_folder_label()
        self._stats_dirty = True
        self.refresh()

    @Slot()
    def refresh(self) -> None:
        """Recompute statistics in the background with smooth shimmer loading."""
        self._load_history()
        if self._runner.running:
            self._refresh_again = True
            return
        self._stats_dirty = False
        self._refresh_button.setEnabled(False)
        self._spinner.show()
        if not self._has_loaded_once:
            for card in (self._files, self._storage, self._waiting):
                card.set_loading(True)
            self._chart.set_loading(True)
        self._runner.start(
            StatsWorker(self._ctx.root, self._ctx.classifier),
            self._on_stats,
            self._on_stats_error,
        )

    @Slot(object)
    def _on_stats(self, stats: FolderStats) -> None:
        self._has_loaded_once = True
        self._banner.dismiss()
        self._files.set_value(
            f"{stats.total_files:,}",
            f"{stats.organised_files:,} sorted into folders",
            numeric_value=float(stats.total_files),
            formatter=lambda v: f"{int(round(v)):,}",
        )
        self._storage.set_value(
            format_size(stats.total_bytes),
            f"{format_size(stats.organised_bytes)} organised",
            numeric_value=float(stats.total_bytes),
            formatter=lambda v: format_size(int(round(v))),
        )
        self._waiting.set_value(
            f"{stats.loose_files:,}",
            format_size(stats.loose_bytes) if stats.loose_files else "All tidy",
            numeric_value=float(stats.loose_files),
            formatter=lambda v: f"{int(round(v)):,}",
        )
        self._chart.set_data(stats.categories, animate=True)
        self._finish_refresh()

    @Slot(str)
    def _on_stats_error(self, message: str) -> None:
        self._has_loaded_once = True
        self._banner.show_message(message, variant="error")
        for card in (self._files, self._storage, self._waiting):
            card.set_value("–")
        self._chart.set_data({}, animate=False)
        self._finish_refresh()

    def _finish_refresh(self) -> None:
        self._refresh_button.setEnabled(True)
        self._spinner.hide()
        if self._refresh_again:
            self._refresh_again = False
            self.refresh()

    def _load_history(self) -> None:
        try:
            sessions = self._ctx.history.list_sessions(limit=8)
        except Exception:  # noqa: BLE001 - dashboard must still open
            log.exception("Could not load history")
            self._last.setText("History could not be loaded. See the log file.")
            self._last_meta.setText("")
            self._last_badge.set_status("Error", variant="danger")
            return
        self._last_sessions = sessions
        self._render_sessions(sessions)

    def _render_sessions(self, sessions: list[SessionSummary]) -> None:
        self._activity.clear()
        if not sessions:
            self._last.setText("No organisation sessions yet.")
            self._last_meta.setText("Scan your folder on the Organiser page to run your first safe sort.")
            self._last_badge.set_status("None", variant="neutral")
            self._activity_stack.setCurrentIndex(0)
            return

        latest = sessions[0]
        self._last.setText(describe_session(latest))
        op = latest.operation
        self._last_meta.setText(
            f"Session #{op.id} · {'Manual run' if op.mode is OperationMode.MANUAL else 'Automatic watcher'}"
        )
        self._last_badge.set_status(
            op.status.value.capitalize(), variant=session_badge_variant(op.status)
        )

        self._activity_stack.setCurrentIndex(1)
        for summary in sessions:
            row_widget = _ActivityRow(summary, self._theme)
            item = QListWidgetItem()
            item.setSizeHint(row_widget.sizeHint())
            self._activity.addItem(item)
            self._activity.setItemWidget(item, row_widget)

    def shutdown(self) -> None:
        """Stop background work and animations (window closing)."""
        self._spinner.stop()
        self._activity_skeleton.stop()
        self._banner.stop_animations()
        self._monitor_badge.stop()
        self._chart.stop_animations()
        for card in self._cards:
            card.stop_animations()
        self._runner.shutdown()
