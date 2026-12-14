"""Duplicates page: identify-only duplicate file finder using SHA-256."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cinora.context import AppContext
from cinora.gui.widgets.stat_card import Card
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
    """Scans for identical files by size and SHA-256 (identify-only)."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._runner = TaskRunner(self)
        self._report: DuplicateReport | None = None

        title = QLabel("Duplicates")
        title.setObjectName("PageTitle")
        self._folder = QLabel()
        self._folder.setObjectName("Muted")
        self._folder.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        heading = QVBoxLayout()
        heading.setSpacing(2)
        heading.addWidget(title)
        heading.addWidget(self._folder)

        controls_card = Card()
        controls_layout = QHBoxLayout(controls_card)
        controls_layout.setContentsMargins(16, 12, 16, 12)
        controls_layout.setSpacing(10)

        self._scan_btn = QPushButton("Scan for Duplicates")
        self._scan_btn.clicked.connect(self.scan)
        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setObjectName("Secondary")
        self._cancel_btn.clicked.connect(self._runner.cancel)
        self._include_subs = QCheckBox("Include category folders")
        self._include_subs.setChecked(True)
        self._summary = QLabel("Identify-only: nothing is deleted")
        self._summary.setObjectName("Muted")

        controls_layout.addWidget(self._scan_btn)
        controls_layout.addWidget(self._cancel_btn)
        controls_layout.addWidget(self._include_subs)
        controls_layout.addStretch(1)
        controls_layout.addWidget(self._summary)

        self._banner = QLabel()
        self._banner.setObjectName("Banner")
        self._banner.setWordWrap(True)
        self._banner.hide()

        self._progress_box = QWidget()
        prog_layout = QHBoxLayout(self._progress_box)
        prog_layout.setContentsMargins(0, 0, 0, 0)
        prog_layout.setSpacing(10)
        self._progress_bar = QProgressBar()
        self._progress_bar.setFixedHeight(10)
        self._progress_label = QLabel("")
        self._progress_label.setObjectName("Muted")
        prog_layout.addWidget(self._progress_bar, 1)
        prog_layout.addWidget(self._progress_label)
        self._progress_box.hide()

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(["Group", "File", "Location", "Size", "Action"])
        self._table.setAlternatingRowColors(True)
        self._table.setShowGrid(False)
        self._table.setWordWrap(False)
        self._table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(42)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(0, 74)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(1, 175)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(3, 76)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(4, 128)

        self._empty_label = QLabel(
            "Click 'Scan for Duplicates' to find identical files by SHA-256.\n"
            "Cinora only identifies duplicates and never deletes your files."
        )
        self._empty_label.setObjectName("EmptyState")
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_label.setWordWrap(True)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._empty_label)
        self._stack.addWidget(self._table)

        results_card = Card()
        results_layout = QVBoxLayout(results_card)
        results_layout.setContentsMargins(18, 16, 18, 16)
        results_layout.setSpacing(10)
        results_layout.addWidget(self._progress_box)
        results_layout.addWidget(self._stack, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)
        layout.addLayout(heading)
        layout.addWidget(controls_card)
        layout.addWidget(self._banner)
        layout.addWidget(results_card, 1)

        self._update_folder_label()
        self._sync_controls(busy=False)

    def _update_folder_label(self) -> None:
        self._folder.setText(f"Folder: {self._ctx.root}")

    def folder_changed(self) -> None:
        self._update_folder_label()
        self._report = None
        self._table.setRowCount(0)
        self._empty_label.setText(
            "Click 'Scan for Duplicates' to find identical files by SHA-256.\n"
            "Cinora only identifies duplicates and never deletes your files."
        )
        self._stack.setCurrentIndex(0)
        self._banner.hide()

    @Slot()
    def scan(self) -> None:
        if self._runner.running:
            return
        self._banner.hide()
        self._progress_box.show()
        self._progress_bar.setRange(0, 0)
        self._progress_label.setText("Grouping files by size...")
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
        self._progress_bar.setValue(current)
        self._progress_label.setText(f"{current}/{total} · {message}")

    @Slot(object)
    def _on_scan_done(self, report: DuplicateReport) -> None:
        self._progress_box.hide()
        self._report = report
        self._populate(report)
        if report.cancelled:
            self._show_banner(
                f"Scan cancelled after checking {report.files_scanned} file(s)."
            )
        elif not report.groups:
            self._show_banner(
                f"No duplicates found across {report.files_scanned} file(s)."
            )
        else:
            self._show_banner(
                f"Found {len(report.groups)} duplicate group(s) "
                f"({report.duplicate_file_count} extra copies · "
                f"{format_size(report.total_wasted_bytes)} reclaimable)."
            )
        self._sync_controls(busy=False)

    @Slot(str)
    def _on_scan_error(self, message: str) -> None:
        self._progress_box.hide()
        self._show_banner(message)
        self._sync_controls(busy=False)

    def _populate(self, report: DuplicateReport) -> None:
        rows: list[tuple[int, str, Path, int]] = []
        for idx, group in enumerate(report.groups, start=1):
            for path in group.paths:
                rows.append((idx, group.sha256[:8], path, group.size))

        self._table.setRowCount(len(rows))
        if not rows:
            self._empty_label.setText(
                f"No duplicate files found across {report.files_scanned} scanned file(s)."
            )
            self._stack.setCurrentIndex(0)
            return

        self._stack.setCurrentIndex(1)
        for row, (group_idx, short_hash, path, size) in enumerate(rows):
            grp_item = QTableWidgetItem(f"#{group_idx}")
            grp_item.setToolTip(f"SHA-256: {short_hash}...")
            name_item = QTableWidgetItem(path.name)
            name_item.setToolTip(path.name)
            try:
                rel_loc = str(path.parent.relative_to(report.root))
                loc_text = "." if rel_loc == "." else rel_loc
            except ValueError:
                loc_text = str(path.parent)
            loc_item = QTableWidgetItem(loc_text)
            loc_item.setToolTip(str(path))

            self._table.setItem(row, 0, grp_item)
            self._table.setItem(row, 1, name_item)
            self._table.setItem(row, 2, loc_item)
            self._table.setItem(row, 3, QTableWidgetItem(format_size(size)))

            btn = QPushButton("Open Folder")
            btn.setObjectName("CompactSecondary")
            btn.setMinimumWidth(106)
            btn.clicked.connect(lambda _checked=False, p=path: _reveal_in_explorer(p))
            holder = QWidget()
            holder_layout = QHBoxLayout(holder)
            holder_layout.setContentsMargins(6, 4, 6, 4)
            holder_layout.addWidget(btn)
            self._table.setCellWidget(row, 4, holder)

    def _show_banner(self, text: str) -> None:
        self._banner.setText(text)
        self._banner.show()

    def _sync_controls(self, *, busy: bool) -> None:
        self._scan_btn.setEnabled(not busy)
        self._cancel_btn.setEnabled(busy)
        self._include_subs.setEnabled(not busy)
        if self._report is None:
            self._summary.setText("Identify-only: nothing is deleted")
        else:
            self._summary.setText(
                f"{len(self._report.groups)} group(s) · "
                f"{format_size(self._report.total_wasted_bytes)} reclaimable"
            )

    def shutdown(self) -> None:
        self._runner.shutdown()
