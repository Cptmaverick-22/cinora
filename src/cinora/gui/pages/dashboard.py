"""Redesigned DashboardPage matching AI Studio v2.1 with real stats & history wiring."""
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
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from cinora.context import AppContext
from cinora.database.repositories import OperationMode, OperationStatus
from cinora.gui.icons import get_icon, render_pixmap
from cinora.gui.theme import SPACE_PAGE_X, SPACE_PAGE_Y, ThemePalette, get_palette
from cinora.gui.widgets.badges import StatusLabel
from cinora.gui.widgets.card import Card
from cinora.gui.widgets.category_chart import CategoryBarData, CategoryChart
from cinora.gui.widgets.stat_card import StatCard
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
        "Manual" if op.mode is OperationMode.MANUAL else "Auto-Monitor",
        op.status.value.capitalize(),
        f"{moved} moved",
    ]
    if counts.get("FAILED"):
        parts.append(f"{counts['FAILED']} failed")
    if counts.get("UNDONE"):
        parts.append(f"{counts['UNDONE']} undone")
    return " · ".join(parts)


def session_status_display(summary: SessionSummary) -> tuple[str, str]:
    """Return (label, tone) for a SessionSummary."""
    op, counts = summary.operation, summary.counts
    completed = counts.get("COMPLETED", 0)
    undone = counts.get("UNDONE", 0)
    if op.status is OperationStatus.COMPLETED and undone > 0 and completed == 0:
        return ("Undone", "neutral")
    if op.status is OperationStatus.COMPLETED and undone > 0 and completed > 0:
        return ("Partially Undone", "neutral")
    if op.status is OperationStatus.COMPLETED:
        return ("Completed", "success")
    if op.status in (OperationStatus.PARTIAL, OperationStatus.CANCELLED, OperationStatus.INTERRUPTED):
        return (op.status.value.capitalize(), "warning")
    if op.status is OperationStatus.FAILED:
        return ("Failed", "danger")
    return (op.status.value.capitalize(), "neutral")


class DashboardPage(QScrollArea):
    """Calm 4-KPI dashboard with category distribution, last session & recent activity."""

    monitoring_toggle_requested = Signal()
    navigate_requested = Signal(int)
    history_session_requested = Signal(int)
    toast_requested = Signal(str, str)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._palette: ThemePalette = get_palette("light")
        self._runner = TaskRunner(self)
        self._refresh_again = False
        self._stats_dirty = True
        self._has_loaded_once = False
        self._last_sessions: list[SessionSummary] = []
        self._last_op_id: int | None = None

        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        container = QWidget()
        self.setWidget(container)
        root = QVBoxLayout(container)
        root.setContentsMargins(SPACE_PAGE_X, SPACE_PAGE_Y, SPACE_PAGE_X, SPACE_PAGE_Y)
        root.setSpacing(20)

        # Header row
        header = QHBoxLayout()
        header.setSpacing(12)
        title_col = QVBoxLayout()
        title_col.setSpacing(6)
        self._title = QLabel("Dashboard")
        self._title.setObjectName("PageTitle")
        self._folder_btn = QPushButton(str(ctx.root))
        self._folder_btn.setObjectName("FolderChip")
        self._folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._folder_btn.setToolTip("Open folder in Explorer")
        self._folder_btn.clicked.connect(lambda: _open_folder(self._ctx.root))
        title_col.addWidget(self._title)
        title_col.addWidget(self._folder_btn, 0, Qt.AlignmentFlag.AlignLeft)
        header.addLayout(title_col, 1)

        self._refresh_btn = QPushButton("  Refresh")
        self._refresh_btn.setObjectName("SecondaryButton")
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.clicked.connect(self.refresh)

        self._organise_btn = QPushButton("Organise Folder →")
        self._organise_btn.setObjectName("PrimaryButton")
        self._organise_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._organise_btn.clicked.connect(lambda: self.navigate_requested.emit(1))

        header.addWidget(self._refresh_btn, 0, Qt.AlignmentFlag.AlignTop)
        header.addWidget(self._organise_btn, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(header)

        # 4-Column KPI Row
        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(14)
        self.kpi_sorted = StatCard("Sorted files", "0", "Across folders")
        self.kpi_size = StatCard("Folder size", "0 B", "Top-level categories")
        self.kpi_waiting = StatCard("Waiting to organise", "0", "All tidy")
        self.kpi_monitor = StatCard("Automatic monitoring", "Off", "New files stay untouched")
        self._monitor_btn = QPushButton("Enable monitoring")
        self._monitor_btn.setObjectName("GhostButton")
        self._monitor_btn.setStyleSheet("padding: 2px 0px; text-align: left; min-height: 18px;")
        self._monitor_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._monitor_btn.clicked.connect(self.monitoring_toggle_requested.emit)
        self.kpi_monitor.content_layout().addWidget(self._monitor_btn, 0, Qt.AlignmentFlag.AlignLeft)

        for idx, card in enumerate((self.kpi_sorted, self.kpi_size, self.kpi_waiting, self.kpi_monitor)):
            kpi_grid.addWidget(card, 0, idx)
            kpi_grid.setColumnStretch(idx, 1)
        root.addLayout(kpi_grid)

        # 2-Column Main Section (Category Distribution 8 : Last Session 4)
        mid_grid = QGridLayout()
        mid_grid.setSpacing(16)

        self._chart_card = Card(padding=(22, 20, 22, 20))
        chart_head = QHBoxLayout()
        chart_title = QLabel("Category distribution")
        chart_title.setObjectName("SectionTitle")
        self._chart_summary = QLabel("0 files")
        self._chart_summary.setObjectName("MutedText")
        chart_head.addWidget(chart_title)
        chart_head.addStretch(1)
        chart_head.addWidget(self._chart_summary)
        self._chart_card.content_layout().addLayout(chart_head)
        self._chart = CategoryChart()
        self._chart_card.content_layout().addWidget(self._chart)
        self._chart_card.content_layout().addStretch(1)

        self._last_card = Card(padding=(22, 20, 22, 20))
        last_head = QHBoxLayout()
        last_title = QLabel("Last session")
        last_title.setObjectName("SectionTitle")
        self._last_status = StatusLabel("None", "neutral")
        last_head.addWidget(last_title)
        last_head.addStretch(1)
        last_head.addWidget(self._last_status)
        self._last_card.content_layout().addLayout(last_head)

        self._last_count = QLabel("0")
        self._last_sub = QLabel("No runs yet")
        self._last_sub.setObjectName("MutedText")

        self._meta_when_val = QLabel("—")
        self._meta_when_val.setObjectName("MonoText")
        self._meta_trigger_val = QLabel("—")
        self._meta_trigger_val.setObjectName("MonoText")
        self._meta_undone_val = QLabel("0")
        self._meta_undone_val.setObjectName("MonoText")

        meta_grid = QGridLayout()
        meta_grid.setVerticalSpacing(6)
        meta_grid.setHorizontalSpacing(10)
        for r, (label, widget) in enumerate(
            (
                ("When", self._meta_when_val),
                ("Trigger", self._meta_trigger_val),
                ("Undone", self._meta_undone_val),
            )
        ):
            k_lbl = QLabel(label)
            k_lbl.setObjectName("MutedText")
            meta_grid.addWidget(k_lbl, r, 0)
            meta_grid.addWidget(widget, r, 1, Qt.AlignmentFlag.AlignRight)
        meta_grid.setColumnStretch(0, 1)

        self._view_history_btn = QPushButton("View in History →")
        self._view_history_btn.setObjectName("GhostButton")
        self._view_history_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._view_history_btn.clicked.connect(self._open_last_in_history)

        self._last_card.content_layout().addWidget(self._last_count)
        self._last_card.content_layout().addWidget(self._last_sub)
        self._last_card.content_layout().addSpacing(10)
        self._last_card.content_layout().addLayout(meta_grid)
        self._last_card.content_layout().addStretch(1)
        self._last_card.content_layout().addWidget(self._view_history_btn, 0, Qt.AlignmentFlag.AlignLeft)

        mid_grid.addWidget(self._chart_card, 0, 0)
        mid_grid.addWidget(self._last_card, 0, 1)
        mid_grid.setColumnStretch(0, 8)
        mid_grid.setColumnStretch(1, 4)
        root.addLayout(mid_grid)

        # Recent Activity Card
        self._activity_card = Card(padding=(0, 0, 0, 0))
        act_head = QWidget()
        ahl = QHBoxLayout(act_head)
        ahl.setContentsMargins(22, 16, 22, 12)
        act_title = QLabel("Recent activity")
        act_title.setObjectName("SectionTitle")
        act_cap = QLabel("Latest 5 runs")
        act_cap.setObjectName("MutedText")
        ahl.addWidget(act_title)
        ahl.addStretch(1)
        ahl.addWidget(act_cap)
        self._activity_card.content_layout().addWidget(act_head)

        self._activity_rows = QVBoxLayout()
        self._activity_rows.setContentsMargins(0, 0, 0, 8)
        self._activity_rows.setSpacing(0)
        self._activity_card.content_layout().addLayout(self._activity_rows)
        root.addWidget(self._activity_card)

        root.addStretch(1)
        self.apply_palette(self._palette)
        self._load_history()

    def _open_last_in_history(self) -> None:
        if self._last_op_id is not None:
            self.history_session_requested.emit(self._last_op_id)
        else:
            self.navigate_requested.emit(3)

    def apply_palette(self, p: ThemePalette) -> None:
        self._palette = p
        self._folder_btn.setIcon(get_icon("folder", p.accent, size=14))
        self._refresh_btn.setIcon(get_icon("refresh", p.text_secondary, size=14))
        self._last_count.setStyleSheet(
            f'font-family: "Segoe UI Variable Display", "Segoe UI", sans-serif; '
            f"font-size: 32px; font-weight: 700; color: {p.text_primary};"
        )
        for card in (
            self.kpi_sorted,
            self.kpi_size,
            self.kpi_waiting,
            self.kpi_monitor,
            self._chart_card,
            self._last_card,
            self._activity_card,
        ):
            card.apply_palette(p)
        self._chart.apply_palette(p)
        self._last_status.apply_palette(p)
        if self._last_sessions:
            self._render_sessions(self._last_sessions)

    def set_theme(self, mode: str) -> None:
        self.apply_palette(get_palette(mode))

    def set_monitoring_status(self, status: str) -> None:
        if status == "Active":
            self.kpi_monitor.set_value_text("Active")
            self.kpi_monitor.set_subtitle("Watching for new downloads")
            self._monitor_btn.setText("Pause watching")
        elif status == "Paused":
            self.kpi_monitor.set_value_text("Paused")
            self.kpi_monitor.set_subtitle("Watching is paused")
            self._monitor_btn.setText("Resume watching")
        else:
            self.kpi_monitor.set_value_text("Off")
            self.kpi_monitor.set_subtitle("New files stay untouched")
            self._monitor_btn.setText("Enable monitoring")

    def mark_dirty(self) -> None:
        self._stats_dirty = True

    def ensure_fresh(self) -> None:
        if self._stats_dirty or not self._has_loaded_once:
            self.refresh()
        else:
            self._load_history()

    def folder_changed(self) -> None:
        self._folder_btn.setText(str(self._ctx.root))
        self._stats_dirty = True
        self.refresh()

    @Slot()
    def refresh(self) -> None:
        self._load_history()
        if self._runner.running:
            self._refresh_again = True
            return
        self._stats_dirty = False
        self._refresh_btn.setEnabled(False)
        self._runner.start(
            StatsWorker(self._ctx.root, self._ctx.classifier),
            self._on_stats,
            self._on_stats_error,
        )

    @Slot(object)
    def _on_stats(self, stats: FolderStats) -> None:
        self._has_loaded_once = True
        active_cats = sum(1 for s in stats.categories.values() if s.count > 0)
        self.kpi_sorted.set_value_animated(stats.total_files)
        self.kpi_sorted.set_subtitle(
            f"Across {active_cats} folder{'s' if active_cats != 1 else ''}"
            if active_cats
            else "No files yet"
        )
        self.kpi_size.set_value_text(format_size(stats.total_bytes))
        self.kpi_size.set_subtitle(f"{format_size(stats.organised_bytes)} organised")
        self.kpi_waiting.set_value_animated(stats.loose_files)
        self.kpi_waiting.set_subtitle(
            format_size(stats.loose_bytes) if stats.loose_files else "All tidy"
        )

        total_count = max(1, stats.total_files)
        bars: list[CategoryBarData] = []
        for name, cat in sorted(
            ((n, s) for n, s in stats.categories.items() if s.count > 0),
            key=lambda kv: (kv[1].count, kv[1].size),
            reverse=True,
        ):
            pct = max(1, int(round((cat.count / total_count) * 100)))
            bars.append(
                CategoryBarData(
                    name=name,
                    count=cat.count,
                    size_text=format_size(cat.size),
                    percentage=pct,
                )
            )
        self._chart_summary.setText(
            f"{stats.total_files:,} files · {format_size(stats.total_bytes)}"
        )
        self._chart.set_data(bars)
        self._finish_refresh()

    @Slot(str)
    def _on_stats_error(self, message: str) -> None:
        self._has_loaded_once = True
        self.toast_requested.emit(message, "error")
        self.kpi_sorted.set_value_text("–")
        self.kpi_size.set_value_text("–")
        self.kpi_waiting.set_value_text("–")
        self._chart_summary.setText("Unable to read folder")
        self._chart.set_data([])
        self._finish_refresh()

    def _finish_refresh(self) -> None:
        self._refresh_btn.setEnabled(True)
        if self._refresh_again:
            self._refresh_again = False
            self.refresh()

    def _load_history(self) -> None:
        try:
            sessions = self._ctx.history.list_sessions(limit=5)
        except Exception:  # noqa: BLE001
            log.exception("Could not load history")
            return
        self._last_sessions = sessions
        self._render_sessions(sessions)

    def _render_sessions(self, sessions: list[SessionSummary]) -> None:
        while self._activity_rows.count():
            item = self._activity_rows.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

        p = self._palette
        if not sessions:
            self._last_op_id = None
            self._last_count.setText("0")
            self._last_sub.setText("No organisation sessions yet")
            self._meta_when_val.setText("—")
            self._meta_trigger_val.setText("—")
            self._meta_undone_val.setText("0")
            self._last_status.set_status("Idle", "neutral")

            empty = QLabel("Nothing has been organised yet. Run the Organiser to start journaling.")
            empty.setObjectName("MutedText")
            empty.setWordWrap(True)
            empty.setContentsMargins(22, 16, 22, 22)
            self._activity_rows.addWidget(empty)
            return

        latest = sessions[0]
        op, counts = latest.operation, latest.counts
        self._last_op_id = op.id
        moved = counts.get("COMPLETED", 0) + counts.get("UNDONE", 0) + counts.get("UNDO_PENDING", 0)
        undone = counts.get("UNDONE", 0)
        st_text, st_tone = session_status_display(latest)

        self._last_count.setText(f"{moved:,}")
        self._last_sub.setText(f"files moved in Session #{op.id}")
        self._meta_when_val.setText(format_local_time(op.started_at))
        self._meta_trigger_val.setText(
            "Manual" if op.mode is OperationMode.MANUAL else "Auto-Monitor"
        )
        self._meta_undone_val.setText(str(undone))
        self._last_status.set_status(st_text, st_tone)

        for summary in sessions:
            s_op, s_counts = summary.operation, summary.counts
            is_auto = s_op.mode is OperationMode.AUTOMATIC
            s_moved = (
                s_counts.get("COMPLETED", 0)
                + s_counts.get("UNDONE", 0)
                + s_counts.get("UNDO_PENDING", 0)
            )
            s_undone = s_counts.get("UNDONE", 0)
            s_failed = s_counts.get("FAILED", 0)
            details = [format_local_time(s_op.started_at), f"{s_moved} moved"]
            if s_undone:
                details.append(f"{s_undone} undone")
            if s_failed:
                details.append(f"{s_failed} failed")

            row = QWidget()
            row.setObjectName("ActivityRow")
            hl = QHBoxLayout(row)
            hl.setContentsMargins(22, 11, 22, 11)
            hl.setSpacing(12)

            icon_lbl = QLabel()
            icon_lbl.setFixedSize(34, 34)
            icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon_lbl.setPixmap(
                render_pixmap("activity" if is_auto else "folder_check", p.accent, size=16)
            )
            icon_lbl.setStyleSheet(f"background-color: {p.accent_soft}; border-radius: 8px;")

            col = QVBoxLayout()
            col.setSpacing(2)
            t_lbl = QLabel("Auto-monitor run" if is_auto else "Manual organisation")
            t_lbl.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {p.text_primary};")
            s_lbl = QLabel(" · ".join(details))
            s_lbl.setStyleSheet(
                f'font-family: "Cascadia Mono", "Consolas", monospace; font-size: 12px; color: {p.text_muted};'
            )
            col.addWidget(t_lbl)
            col.addWidget(s_lbl)

            r_text, r_tone = session_status_display(summary)
            status = StatusLabel(r_text, r_tone)
            status.apply_palette(p)

            hl.addWidget(icon_lbl)
            hl.addLayout(col, 1)
            hl.addWidget(status)

            row.setStyleSheet(
                f"QWidget#ActivityRow {{ border-top: 1px solid {p.border_subtle}; }}"
                f"QWidget#ActivityRow:hover {{ background-color: {p.surface_hover}; }}"
            )
            row.mousePressEvent = lambda _e, oid=s_op.id: self.history_session_requested.emit(oid)  # type: ignore[method-assign]
            row.setCursor(Qt.CursorShape.PointingHandCursor)
            self._activity_rows.addWidget(row)

    def shutdown(self) -> None:
        self._chart.stop_animations()
        for card in (self.kpi_sorted, self.kpi_size, self.kpi_waiting, self.kpi_monitor):
            card.stop_animations()
        self._runner.shutdown()
