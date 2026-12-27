"""Duplicates page: identify-only duplicate finder with summary KPIs & shimmer loading."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Slot
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cinora.context import AppContext
from cinora.gui.icons import get_icon
from cinora.gui.theme import tokens_for
from cinora.gui.widgets.animations import ToastBanner
from cinora.gui.widgets.badges import StatusBadge, ToggleSwitch
from cinora.gui.widgets.empty_state import EmptyStateWidget
from cinora.gui.widgets.loading import ShimmerSkeleton, SmoothProgressBar, SpinnerWidget
from cinora.gui.widgets.stat_card import Card, StatCard
from cinora.services.duplicates import DuplicateReport
from cinora.utils.formatting import format_size
from cinora.workers.base import TaskRunner
from cinora.workers.duplicate_worker import DuplicateScanWorker


def _reveal_in_explorer(path: Path) -> None:
    if sys.platform == "win32" and path.exists():
        subprocess.Popen(["explorer", "/select,", str(path)])
        return
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))


class DuplicatesPage(QWidget):
    """Scans for identical files by size -> partial hash -> full SHA-256 (identify-only)."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._theme = "auto"
        self._runner = TaskRunner(self)
        self._report: DuplicateReport | None = None

        title = QLabel("Duplicates")
        title.setObjectName("PageTitle")
        self._folder = QLabel()
        self._folder.setObjectName("FolderChip")
        self._folder.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        heading = QVBoxLayout()
        heading.setSpacing(5)
        heading.addWidget(title)
        heading.addWidget(self._folder, 0, Qt.AlignmentFlag.AlignLeft)

        self._controls_card = Card()
        controls_layout = QHBoxLayout(self._controls_card)
        controls_layout.setContentsMargins(16, 13, 16, 13)
        controls_layout.setSpacing(12)

        self._scan_btn = QPushButton("Scan for Duplicates")
        self._scan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._scan_btn.clicked.connect(self.scan)
        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setObjectName("Secondary")
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.clicked.connect(self._runner.cancel)
        self._include_subs = ToggleSwitch("Include category folders")
        self._include_subs.setChecked(True)
        self._safety_badge = StatusBadge("Identify-only · Never deletes", variant="success")

        controls_layout.addWidget(self._scan_btn)
        controls_layout.addWidget(self._cancel_btn)
        controls_layout.addWidget(self._include_subs)
        controls_layout.addStretch(1)
        controls_layout.addWidget(self._safety_badge)

        # Mini KPI strip shown once a scan completes with results.
        self._kpi_strip = QWidget()
        self._kpi_groups = StatCard("Duplicate groups", icon_name="layers", accent_key="primary")
        self._kpi_extras = StatCard("Extra copies", icon_name="duplicates", accent_key="warning")
        self._kpi_reclaim = StatCard("Reclaimable space", icon_name="hard_drive", accent_key="info")
        kpi_grid = QGridLayout(self._kpi_strip)
        kpi_grid.setContentsMargins(0, 0, 0, 0)
        kpi_grid.setSpacing(14)
        for col, card in enumerate((self._kpi_groups, self._kpi_extras, self._kpi_reclaim)):
            kpi_grid.addWidget(card, 0, col)
            kpi_grid.setColumnStretch(col, 1)
        self._kpi_strip.hide()

        self._banner = ToastBanner()

        self._progress_box = QWidget()
        prog_layout = QHBoxLayout(self._progress_box)
        prog_layout.setContentsMargins(0, 0, 0, 0)
        prog_layout.setSpacing(10)
        self._progress_spinner = SpinnerWidget(16)
        self._progress_bar = SmoothProgressBar(height=8)
        self._progress_label = QLabel("")
        self._progress_label.setObjectName("Muted")
        prog_layout.addWidget(self._progress_spinner)
        prog_layout.addWidget(self._progress_bar, 1)
        prog_layout.addWidget(self._progress_label)
        self._progress_box.hide()

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(["Group", "File", "Location", "Size", "Action"])
        self._table.setAlternatingRowColors(False)
        self._table.setShowGrid(False)
        self._table.setWordWrap(False)
        self._table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(44)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(0, 82)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(1, 185)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(3, 82)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(4, 134)

        self._empty_state = EmptyStateWidget(
            "shield",
            "Find duplicate files safely",
            "Cinora groups files by size, pre-filters large files with head/tail hashing, then verifies exact matches with full SHA-256.",
            cta_text="Scan for Duplicates",
            cta_icon="search",
            badge_text="Identify-only · Zero deletions",
        )
        self._empty_state.action_clicked.connect(self.scan)
        self._skeleton = ShimmerSkeleton(mode="table", rows=7, cols=4, height=260)

        self._empty_or_loading = QStackedWidget()
        self._empty_or_loading.addWidget(self._empty_state)
        self._empty_or_loading.addWidget(self._skeleton)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._empty_or_loading)
        self._stack.addWidget(self._table)

        self._results_card = Card()
        results_layout = QVBoxLayout(self._results_card)
        results_layout.setContentsMargins(18, 16, 18, 16)
        results_layout.setSpacing(10)
        results_layout.addWidget(self._progress_box)
        results_layout.addWidget(self._stack, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(14)
        layout.addLayout(heading)
        layout.addWidget(self._controls_card)
        layout.addWidget(self._kpi_strip)
        layout.addWidget(self._banner)
        layout.addWidget(self._results_card, 1)

        self._update_folder_label()
        self._apply_icons()
        self._sync_controls(busy=False)

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self._controls_card.set_theme(theme)
        self._results_card.set_theme(theme)
        for card in (self._kpi_groups, self._kpi_extras, self._kpi_reclaim):
            card.set_theme(theme)
        self._include_subs.set_theme(theme)
        self._safety_badge.set_theme(theme)
        self._banner.set_theme(theme)
        self._progress_spinner.set_theme(theme)
        self._progress_bar.set_theme(theme)
        self._empty_state.set_theme(theme)
        self._skeleton.set_theme(theme)
        self._apply_icons()
        if self._report is not None and self._report.groups:
            self._populate(self._report)

    def _apply_icons(self) -> None:
        self._scan_btn.setIcon(get_icon("search", "#FFFFFF", size=14))

    def _update_folder_label(self) -> None:
        self._folder.setText(str(self._ctx.root))

    def folder_changed(self) -> None:
        self._update_folder_label()
        self._report = None
        self._table.setRowCount(0)
        self._kpi_strip.hide()
        self._empty_state.set_content(
            "Find duplicate files safely",
            "Cinora groups files by size, pre-filters large files with head/tail hashing, then verifies exact matches with full SHA-256.",
        )
        self._empty_or_loading.setCurrentIndex(0)
        self._stack.setCurrentIndex(0)
        self._banner.dismiss()
        self._sync_controls(busy=False)

    @Slot()
    def scan(self) -> None:
        if self._runner.running:
            return
        self._banner.dismiss()
        self._kpi_strip.hide()
        self._progress_box.show()
        self._progress_bar.setRange(0, 0)
        self._progress_label.setText("Grouping files by size...")
        self._empty_or_loading.setCurrentIndex(1)
        self._stack.setCurrentIndex(0)
        self._sync_controls(busy=True)
        self._runner.start(
            DuplicateScanWorker(
                self._ctx.root,
                include_subfolders=self._include_subs.isChecked(),
            ),
            self._on_scan_done,
            self._on_scan_error,
            self._on_progress,
        )

    @Slot(int, int, str)
    def _on_progress(self, current: int, total: int, message: str) -> None:
        self._progress_bar.setRange(0, max(total, 1))
        self._progress_bar.setValue(current, animate=True)
        self._progress_label.setText(f"{current}/{total} · {message}")

    @Slot(object)
    def _on_scan_done(self, report: DuplicateReport) -> None:
        self._progress_box.hide()
        self._empty_or_loading.setCurrentIndex(0)
        self._report = report
        self._populate(report)
        if report.cancelled:
            self._show_banner(
                f"Scan cancelled after checking {report.files_scanned} file(s).",
                variant="warning",
            )
        elif not report.groups:
            self._show_banner(
                f"No duplicates found across {report.files_scanned} file(s).",
                variant="success",
            )
        else:
            self._show_banner(
                f"Found {len(report.groups)} duplicate group(s) "
                f"({report.duplicate_file_count} extra copies · "
                f"{format_size(report.total_wasted_bytes)} reclaimable).",
                variant="info",
            )
        self._sync_controls(busy=False)

    @Slot(str)
    def _on_scan_error(self, message: str) -> None:
        self._progress_box.hide()
        self._empty_or_loading.setCurrentIndex(0)
        self._show_banner(message, variant="error")
        self._sync_controls(busy=False)

    def _populate(self, report: DuplicateReport) -> None:
        t = tokens_for(self._theme)
        rows: list[tuple[int, str, Path, int]] = []
        for idx, group in enumerate(report.groups, start=1):
            for path in group.paths:
                rows.append((idx, group.sha256, path, group.size))

        if not rows:
            self._kpi_strip.hide()
            self._table.setRowCount(0)
            self._empty_state.set_content(
                "No duplicate files found",
                f"Checked {report.files_scanned} file(s) with zero exact SHA-256 matches.",
            )
            self._empty_or_loading.setCurrentIndex(0)
            self._stack.setCurrentIndex(0)
            return

        self._kpi_strip.show()
        self._kpi_groups.set_value(
            f"{len(report.groups):,}",
            f"Across {report.files_scanned:,} scanned files",
            numeric_value=float(len(report.groups)),
            formatter=lambda v: f"{int(round(v)):,}",
        )
        self._kpi_extras.set_value(
            f"{report.duplicate_file_count:,}",
            "Identical verified copies",
            numeric_value=float(report.duplicate_file_count),
            formatter=lambda v: f"{int(round(v)):,}",
        )
        self._kpi_reclaim.set_value(
            format_size(report.total_wasted_bytes),
            "Could be freed manually",
            numeric_value=float(report.total_wasted_bytes),
            formatter=lambda v: format_size(int(round(v))),
        )

        self._stack.setCurrentIndex(1)
        self._table.setUpdatesEnabled(False)
        try:
            self._table.setRowCount(len(rows))
            band_a = QColor(t["surface"])
            band_b = QColor(t["alt_row"])
            for row, (group_idx, full_hash, path, size) in enumerate(rows):
                bg = band_a if group_idx % 2 == 1 else band_b
                short_hash = full_hash[:8]
                grp_badge = StatusBadge(f"#{group_idx}", variant="accent" if group_idx % 2 == 1 else "info")
                grp_badge.set_theme(self._theme)
                grp_badge.setToolTip(f"SHA-256: {full_hash}")
                grp_holder = QWidget()
                grp_holder.setStyleSheet(f"background: {bg.name()};")
                grp_layout = QHBoxLayout(grp_holder)
                grp_layout.setContentsMargins(8, 0, 4, 0)
                grp_layout.addWidget(grp_badge, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                self._table.setCellWidget(row, 0, grp_holder)

                name_item = QTableWidgetItem(path.name)
                name_item.setToolTip(f"{path.name}\nSHA-256: {short_hash}...")
                name_item.setBackground(bg)
                try:
                    rel_loc = str(path.parent.relative_to(report.root))
                    loc_text = "Root folder" if rel_loc == "." else rel_loc
                except ValueError:
                    loc_text = str(path.parent)
                loc_item = QTableWidgetItem(loc_text)
                loc_item.setToolTip(str(path))
                loc_item.setBackground(bg)
                size_item = QTableWidgetItem(format_size(size))
                size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                size_item.setBackground(bg)

                spacer_item = QTableWidgetItem("")
                spacer_item.setBackground(bg)
                self._table.setItem(row, 0, spacer_item)
                self._table.setItem(row, 1, name_item)
                self._table.setItem(row, 2, loc_item)
                self._table.setItem(row, 3, size_item)

                btn = QPushButton("Show File")
                btn.setObjectName("CompactSecondary")
                btn.setIcon(get_icon("external", t["text_secondary"], size=12))
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setMinimumWidth(104)
                btn.clicked.connect(lambda _checked=False, p=path: _reveal_in_explorer(p))
                holder = QWidget()
                holder.setStyleSheet(f"background: {bg.name()};")
                holder_layout = QHBoxLayout(holder)
                holder_layout.setContentsMargins(6, 4, 6, 4)
                holder_layout.addWidget(btn)
                self._table.setCellWidget(row, 4, holder)
        finally:
            self._table.setUpdatesEnabled(True)

    def _show_banner(self, text: str, *, variant: str = "info") -> None:
        self._banner.show_message(text, variant=variant)

    def _sync_controls(self, *, busy: bool) -> None:
        self._scan_btn.setEnabled(not busy)
        self._cancel_btn.setEnabled(busy)
        self._include_subs.setEnabled(not busy)
        if busy:
            self._safety_badge.set_status("Scanning...", variant="accent", dot=True, pulsing=True)
        else:
            self._safety_badge.set_status("Identify-only · Never deletes", variant="success", dot=False, pulsing=False)

    def shutdown(self) -> None:
        self._progress_spinner.stop()
        self._progress_bar.stop()
        self._skeleton.stop()
        self._safety_badge.stop()
        self._banner.stop_animations()
        for card in (self._kpi_groups, self._kpi_extras, self._kpi_reclaim):
            card.stop_animations()
        self._runner.shutdown()
