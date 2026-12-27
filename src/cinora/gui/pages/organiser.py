"""Organiser page: folder picker, scan, live filter, dry-run, smooth progress & move."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cinora.context import AppContext
from cinora.gui.icons import category_accent, category_icon_name, get_icon
from cinora.gui.theme import tokens_for
from cinora.gui.widgets.animations import ToastBanner
from cinora.gui.widgets.badges import StatusBadge, ToggleSwitch
from cinora.gui.widgets.empty_state import EmptyStateWidget
from cinora.gui.widgets.loading import ShimmerSkeleton, SmoothProgressBar, SpinnerWidget
from cinora.gui.widgets.stat_card import Card
from cinora.services.organizer import OrganizePlan, PlanStatus
from cinora.utils.formatting import format_size
from cinora.workers.base import TaskRunner
from cinora.workers.organize_worker import OrganizeOutcome, OrganizeWorker
from cinora.workers.scan_worker import ScanPlanWorker


def _open_folder(path: Path) -> None:
    if sys.platform == "win32" and path.exists():
        subprocess.Popen(["explorer", str(path)])
        return
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


class OrganiserPage(QWidget):
    """Manual organisation workflow: scan -> filter -> preview -> confirm -> execute."""

    folder_changed = Signal()
    organised = Signal()

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._theme = "auto"
        self._runner = TaskRunner(self)
        self._plan: OrganizePlan | None = None
        self._building_table = False

        title = QLabel("Organiser")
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

        self._browse_btn = QPushButton("Change Folder...")
        self._browse_btn.setObjectName("Secondary")
        self._browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._browse_btn.clicked.connect(self._choose_folder)

        heading = QVBoxLayout()
        heading.setSpacing(5)
        heading.addWidget(title)
        heading.addLayout(folder_row)
        top = QHBoxLayout()
        top.addLayout(heading, 1)
        top.addWidget(self._browse_btn, 0, Qt.AlignmentFlag.AlignTop)

        self._controls_card = Card()
        controls_outer = QVBoxLayout(self._controls_card)
        controls_outer.setContentsMargins(16, 13, 16, 13)
        controls_outer.setSpacing(10)

        controls_row1 = QHBoxLayout()
        controls_row1.setSpacing(10)
        self._scan_btn = QPushButton("Scan Folder")
        self._scan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._scan_btn.clicked.connect(self.scan)
        self._organise_btn = QPushButton("Organise (0)")
        self._organise_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._organise_btn.clicked.connect(self._start_organise)
        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setObjectName("Secondary")
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.clicked.connect(self._runner.cancel)
        self._dry_run_chk = ToggleSwitch("Dry-run (simulate only)")

        controls_row1.addWidget(self._scan_btn)
        controls_row1.addWidget(self._organise_btn)
        controls_row1.addWidget(self._cancel_btn)
        controls_row1.addStretch(1)
        controls_row1.addWidget(self._dry_run_chk)

        controls_row2 = QHBoxLayout()
        controls_row2.setSpacing(8)
        self._filter_edit = QLineEdit()
        self._filter_edit.setPlaceholderText("Filter by file name or category...")
        self._filter_edit.setClearButtonEnabled(True)
        self._filter_edit.setMaximumWidth(280)
        self._filter_edit.textChanged.connect(self._apply_filter)
        self._select_all_btn = QPushButton("Select All")
        self._select_all_btn.setObjectName("CompactSecondary")
        self._select_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._select_all_btn.clicked.connect(lambda: self._set_all_included(True))
        self._deselect_all_btn = QPushButton("Deselect All")
        self._deselect_all_btn.setObjectName("CompactSecondary")
        self._deselect_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._deselect_all_btn.clicked.connect(lambda: self._set_all_included(False))
        self._selection_badge = StatusBadge("Ready to scan", variant="neutral")

        controls_row2.addWidget(self._filter_edit)
        controls_row2.addWidget(self._select_all_btn)
        controls_row2.addWidget(self._deselect_all_btn)
        controls_row2.addStretch(1)
        controls_row2.addWidget(self._selection_badge)

        controls_outer.addLayout(controls_row1)
        controls_outer.addLayout(controls_row2)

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
        self._table.setHorizontalHeaderLabels(["Include", "File", "Size", "Category", "Destination"])
        self._table.setAlternatingRowColors(True)
        self._table.setShowGrid(False)
        self._table.setWordWrap(False)
        self._table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(40)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(0, 64)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(1, 180)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(2, 76)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self._table.itemChanged.connect(self._on_item_changed)

        self._empty_state = EmptyStateWidget(
            "organiser",
            "Ready to preview your folder",
            "Click 'Scan Folder' to inspect how loose files will be grouped. Nothing on disk moves until you confirm.",
            cta_text="Scan Folder",
            cta_icon="scan",
            badge_text="Zero overwrites guaranteed",
        )
        self._empty_state.action_clicked.connect(self.scan)
        self._skeleton = ShimmerSkeleton(mode="table", rows=7, cols=4, height=260)

        # Keep index 0 = empty/loading, index 1 = table for test compatibility.
        self._empty_or_loading = QStackedWidget()
        self._empty_or_loading.addWidget(self._empty_state)
        self._empty_or_loading.addWidget(self._skeleton)

        self._preview_stack = QStackedWidget()
        self._preview_stack.addWidget(self._empty_or_loading)
        self._preview_stack.addWidget(self._table)

        self._skipped_label = QLabel("")
        self._skipped_label.setObjectName("Muted")
        self._skipped_label.setWordWrap(True)

        self._table_card = Card()
        table_layout = QVBoxLayout(self._table_card)
        table_layout.setContentsMargins(18, 16, 18, 16)
        table_layout.setSpacing(10)
        table_layout.addWidget(self._progress_box)
        table_layout.addWidget(self._preview_stack, 1)
        table_layout.addWidget(self._skipped_label)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(14)
        layout.addLayout(top)
        layout.addWidget(self._controls_card)
        layout.addWidget(self._banner)
        layout.addWidget(self._table_card, 1)

        self._update_folder_label()
        self._apply_icons()
        self._sync_controls(busy=False)

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self._controls_card.set_theme(theme)
        self._table_card.set_theme(theme)
        self._dry_run_chk.set_theme(theme)
        self._banner.set_theme(theme)
        self._selection_badge.set_theme(theme)
        self._progress_spinner.set_theme(theme)
        self._progress_bar.set_theme(theme)
        self._empty_state.set_theme(theme)
        self._skeleton.set_theme(theme)
        self._apply_icons()
        if self._plan is not None:
            self._populate_table(self._plan)

    def _apply_icons(self) -> None:
        t = tokens_for(self._theme)
        self._open_folder_btn.setIcon(get_icon("folder_open", t["text_secondary"], size=15))
        self._browse_btn.setIcon(get_icon("folder", t["text_secondary"], size=14))
        self._scan_btn.setIcon(get_icon("scan", "#FFFFFF", size=14))
        self._organise_btn.setIcon(get_icon("sparkles", "#FFFFFF", size=14))

    def _update_folder_label(self) -> None:
        self._folder.setText(str(self._ctx.root))

    def folder_changed_externally(self) -> None:
        """Reset stale preview when the active folder or rules change elsewhere."""
        self._update_folder_label()
        self._plan = None
        self._filter_edit.clear()
        self._populate_table(None)
        self._banner.dismiss()
        self._sync_controls(busy=False)

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Choose Folder to Organise", str(self._ctx.root)
        )
        if not chosen:
            return
        self._ctx.root = Path(chosen)
        self._update_folder_label()
        self._plan = None
        self._filter_edit.clear()
        self._populate_table(None)
        self._banner.dismiss()
        self._sync_controls(busy=False)
        self.folder_changed.emit()

    @Slot()
    def scan(self) -> None:
        if self._runner.running:
            return
        self._banner.dismiss()
        self._progress_box.show()
        self._progress_bar.setRange(0, 0)
        self._progress_label.setText("Scanning folder...")
        self._empty_or_loading.setCurrentIndex(1)
        self._preview_stack.setCurrentIndex(0)
        self._sync_controls(busy=True)
        self._runner.start(
            ScanPlanWorker(self._ctx.root, self._ctx.classifier),
            self._on_scan_done,
            self._on_task_error,
        )

    @Slot(object)
    def _on_scan_done(self, plan: OrganizePlan) -> None:
        self._progress_box.hide()
        self._empty_or_loading.setCurrentIndex(0)
        self._plan = plan
        self._populate_table(plan)
        if not plan.items:
            self._show_banner("No loose files waiting to be organised in this folder.", variant="info")
        else:
            blocked = sum(1 for i in plan.items if i.status is PlanStatus.BLOCKED)
            msg = f"Preview ready: {len(plan.executable)} file(s) ready to organise."
            if blocked:
                msg += f" ({blocked} blocked)"
            self._show_banner(msg, variant="warning" if blocked else "success")
        self._sync_controls(busy=False)

    def _populate_table(self, plan: OrganizePlan | None) -> None:
        t = tokens_for(self._theme)
        self._building_table = True
        self._table.setUpdatesEnabled(False)
        try:
            self._table.setRowCount(0)
            if plan is None:
                self._empty_state.set_content(
                    "Ready to preview your folder",
                    "Click 'Scan Folder' to inspect how loose files will be grouped. Nothing on disk moves until you confirm.",
                )
                self._empty_or_loading.setCurrentIndex(0)
                self._preview_stack.setCurrentIndex(0)
                self._skipped_label.setText("")
                self._skipped_label.setToolTip("")
                return
            if not plan.items:
                self._empty_state.set_content(
                    "Everything is already tidy",
                    "No loose files are waiting to be organised in this folder.",
                )
                self._empty_or_loading.setCurrentIndex(0)
                self._preview_stack.setCurrentIndex(0)
            else:
                self._preview_stack.setCurrentIndex(1)

            self._table.setRowCount(len(plan.items))
            for row, item in enumerate(plan.items):
                chk = QTableWidgetItem()
                chk.setData(Qt.ItemDataRole.UserRole, item.source)
                if item.status is PlanStatus.BLOCKED:
                    chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable)
                    chk.setCheckState(Qt.CheckState.Unchecked)
                else:
                    chk.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                    chk.setCheckState(
                        Qt.CheckState.Checked if item.included else Qt.CheckState.Unchecked
                    )
                self._table.setItem(row, 0, chk)

                name_item = QTableWidgetItem(item.source.name)
                name_item.setToolTip(str(item.source))
                self._table.setItem(row, 1, name_item)

                size_item = QTableWidgetItem(format_size(item.size))
                size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._table.setItem(row, 2, size_item)

                accent = category_accent(item.category, t["primary"])
                cat_item = QTableWidgetItem(item.category)
                cat_item.setIcon(get_icon(category_icon_name(item.category), accent, size=15))
                if item.rule_name:
                    cat_item.setToolTip(f"Matched rule: {item.rule_name}")
                self._table.setItem(row, 3, cat_item)

                dest_text = f"{item.category}/{item.destination.name}"
                if item.note:
                    dest_text += f" — {item.note}"
                dest_item = QTableWidgetItem(dest_text)
                dest_item.setToolTip(dest_text)
                self._table.setItem(row, 4, dest_item)

            if plan.skipped:
                preview_names = "\n".join(
                    f"{s.path.name}: {s.reason}" for s in plan.skipped[:25]
                )
                if len(plan.skipped) > 25:
                    preview_names += f"\n...and {len(plan.skipped) - 25} more"
                self._skipped_label.setText(
                    f"Skipped {len(plan.skipped)} protected or incomplete item(s) "
                    "(hover for details)."
                )
                self._skipped_label.setToolTip(preview_names)
            else:
                self._skipped_label.setText("No skipped items.")
                self._skipped_label.setToolTip("")
        finally:
            self._table.setUpdatesEnabled(True)
            self._building_table = False
        self._apply_filter(self._filter_edit.text())

    @Slot(str)
    def _apply_filter(self, query: str) -> None:
        needle = query.strip().lower()
        for row in range(self._table.rowCount()):
            if not needle:
                self._table.setRowHidden(row, False)
                continue
            name = self._table.item(row, 1).text().lower() if self._table.item(row, 1) else ""
            cat = self._table.item(row, 3).text().lower() if self._table.item(row, 3) else ""
            dest = self._table.item(row, 4).text().lower() if self._table.item(row, 4) else ""
            self._table.setRowHidden(row, needle not in name and needle not in cat and needle not in dest)

    @Slot(QTableWidgetItem)
    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._building_table or self._plan is None or item.column() != 0:
            return
        source = item.data(Qt.ItemDataRole.UserRole)
        if source is None:
            return
        try:
            self._plan.set_included(source, item.checkState() == Qt.CheckState.Checked)
        except KeyError:
            return
        self._sync_controls(busy=self._runner.running)

    def _set_all_included(self, included: bool) -> None:
        if self._plan is None:
            return
        self._building_table = True
        self._table.setUpdatesEnabled(False)
        try:
            state = Qt.CheckState.Checked if included else Qt.CheckState.Unchecked
            for row, entry in enumerate(self._plan.items):
                if entry.status is PlanStatus.BLOCKED:
                    continue
                if self._table.isRowHidden(row):
                    continue
                entry.included = included
                cell = self._table.item(row, 0)
                if cell is not None:
                    cell.setCheckState(state)
        finally:
            self._table.setUpdatesEnabled(True)
            self._building_table = False
        self._sync_controls(busy=self._runner.running)

    def _start_organise(self) -> None:
        if self._runner.running or self._plan is None:
            return
        count = len(self._plan.executable)
        if count == 0:
            return
        dry_run = self._dry_run_chk.isChecked()
        if not dry_run:
            answer = QMessageBox.question(
                self,
                "Confirm Organisation",
                f"Move {count} file(s) into category folders inside:\n{self._ctx.root}\n\n"
                "Existing files will never be overwritten, and every move can be undone.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        self._banner.dismiss()
        self._progress_box.show()
        self._progress_bar.setRange(0, count)
        self._progress_bar.setValue(0, animate=False)
        self._progress_label.setText(f"0/{count} · Starting...")
        self._sync_controls(busy=True)
        self._runner.start(
            OrganizeWorker(
                self._ctx.paths.db_file,
                self._plan,
                dry_run=dry_run,
                verify_hash=self._ctx.verify_hash,
            ),
            self._on_organise_done,
            self._on_task_error,
            self._on_progress,
        )

    @Slot(int, int, str)
    def _on_progress(self, current: int, total: int, message: str) -> None:
        self._progress_bar.setRange(0, max(total, 1))
        self._progress_bar.setValue(current, animate=True)
        self._progress_label.setText(f"{current}/{total} · {message}")

    @Slot(object)
    def _on_organise_done(self, outcome: OrganizeOutcome) -> None:
        self._progress_box.hide()
        report = outcome.report
        if outcome.dry_run:
            msg = (
                f"Dry-run complete: {len(report.results)} file(s) would be moved. "
                "Nothing on disk was changed."
            )
            if report.cancelled:
                msg += " (Cancelled early.)"
            self._show_banner(msg, variant="info")
            self._sync_controls(busy=False)
            return

        parts = [f"{report.completed} moved"]
        if report.failed:
            parts.append(f"{report.failed} failed")
        if report.cancelled:
            parts.append("cancelled early")
        variant = "warning" if (report.failed or report.cancelled) else "success"
        self._show_banner("Organisation finished: " + ", ".join(parts) + ".", variant=variant, auto_hide_ms=0 if report.failed else 6000)
        self.organised.emit()
        self._plan = None
        self._populate_table(None)
        self._sync_controls(busy=False)

    @Slot(str)
    def _on_task_error(self, message: str) -> None:
        self._progress_box.hide()
        self._empty_or_loading.setCurrentIndex(0)
        self._show_banner(message, variant="error")
        self._sync_controls(busy=False)

    def _show_banner(self, text: str, *, variant: str = "info", auto_hide_ms: int = 0) -> None:
        self._banner.show_message(text, variant=variant, auto_hide_ms=auto_hide_ms)

    def _sync_controls(self, *, busy: bool) -> None:
        executable = len(self._plan.executable) if self._plan is not None else 0
        has_items = bool(self._plan and self._plan.items)
        self._browse_btn.setEnabled(not busy)
        self._scan_btn.setEnabled(not busy)
        self._dry_run_chk.setEnabled(not busy)
        self._filter_edit.setEnabled(not busy and has_items)
        self._select_all_btn.setEnabled(not busy and has_items)
        self._deselect_all_btn.setEnabled(not busy and has_items)
        self._organise_btn.setText(f"Organise ({executable})")
        self._organise_btn.setEnabled(not busy and executable > 0)
        self._cancel_btn.setEnabled(busy)
        if busy:
            self._selection_badge.set_status("Working...", variant="accent", dot=True, pulsing=True)
        elif self._plan is None:
            self._selection_badge.set_status("Ready to scan", variant="neutral", dot=False, pulsing=False)
        else:
            variant = "accent" if executable > 0 else "neutral"
            self._selection_badge.set_status(
                f"{executable} of {len(self._plan.items)} selected",
                variant=variant,
                dot=False,
                pulsing=False,
            )

    def shutdown(self) -> None:
        """Stop background work and animations when the window closes."""
        self._progress_spinner.stop()
        self._progress_bar.stop()
        self._skeleton.stop()
        self._selection_badge.stop()
        self._banner.stop_animations()
        self._runner.shutdown()
