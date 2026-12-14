"""Organiser page: choose folder, scan, preview, exclude, dry-run and organise."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cinora.context import AppContext
from cinora.gui.theme import category_icon
from cinora.gui.widgets.stat_card import Card
from cinora.services.organizer import OrganizePlan, PlanStatus
from cinora.utils.formatting import format_size
from cinora.workers.base import TaskRunner
from cinora.workers.organize_worker import OrganizeOutcome, OrganizeWorker
from cinora.workers.scan_worker import ScanPlanWorker


class OrganiserPage(QWidget):
    """Manual organisation workflow: scan -> preview -> confirm -> execute."""

    folder_changed = Signal()
    organised = Signal()

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._runner = TaskRunner(self)
        self._plan: OrganizePlan | None = None
        self._building_table = False

        title = QLabel("Organiser")
        title.setObjectName("PageTitle")
        self._folder = QLabel()
        self._folder.setObjectName("Muted")
        self._folder.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._browse_btn = QPushButton("Change Folder...")
        self._browse_btn.setObjectName("Secondary")
        self._browse_btn.clicked.connect(self._choose_folder)

        heading = QVBoxLayout()
        heading.setSpacing(2)
        heading.addWidget(title)
        heading.addWidget(self._folder)
        top = QHBoxLayout()
        top.addLayout(heading, 1)
        top.addWidget(self._browse_btn, 0, Qt.AlignmentFlag.AlignTop)

        controls_card = Card()
        controls_outer = QVBoxLayout(controls_card)
        controls_outer.setContentsMargins(16, 12, 16, 12)
        controls_outer.setSpacing(10)

        controls_row1 = QHBoxLayout()
        controls_row1.setSpacing(10)
        self._scan_btn = QPushButton("Scan Folder")
        self._scan_btn.clicked.connect(self.scan)
        self._organise_btn = QPushButton("Organise (0)")
        self._organise_btn.clicked.connect(self._start_organise)
        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setObjectName("Secondary")
        self._cancel_btn.clicked.connect(self._runner.cancel)
        self._dry_run_chk = QCheckBox("Dry-run (simulate only)")

        controls_row1.addWidget(self._scan_btn)
        controls_row1.addWidget(self._organise_btn)
        controls_row1.addWidget(self._cancel_btn)
        controls_row1.addStretch(1)
        controls_row1.addWidget(self._dry_run_chk)

        controls_row2 = QHBoxLayout()
        controls_row2.setSpacing(10)
        self._select_all_btn = QPushButton("Select All")
        self._select_all_btn.setObjectName("CompactSecondary")
        self._select_all_btn.clicked.connect(lambda: self._set_all_included(True))
        self._deselect_all_btn = QPushButton("Deselect All")
        self._deselect_all_btn.setObjectName("CompactSecondary")
        self._deselect_all_btn.clicked.connect(lambda: self._set_all_included(False))
        self._selection_info = QLabel("Ready to scan")
        self._selection_info.setObjectName("Muted")

        controls_row2.addWidget(self._select_all_btn)
        controls_row2.addWidget(self._deselect_all_btn)
        controls_row2.addStretch(1)
        controls_row2.addWidget(self._selection_info)

        controls_outer.addLayout(controls_row1)
        controls_outer.addLayout(controls_row2)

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
        self._table.setHorizontalHeaderLabels(["Include", "File", "Size", "Category", "Destination"])
        self._table.setAlternatingRowColors(True)
        self._table.setShowGrid(False)
        self._table.setWordWrap(False)
        self._table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(38)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(0, 62)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(1, 155)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(2, 72)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self._table.itemChanged.connect(self._on_item_changed)

        self._empty_label = QLabel(
            "Click 'Scan Folder' to preview how files will be grouped.\n"
            "Nothing on disk is moved until you confirm."
        )
        self._empty_label.setObjectName("EmptyState")
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_label.setWordWrap(True)

        self._preview_stack = QStackedWidget()
        self._preview_stack.addWidget(self._empty_label)
        self._preview_stack.addWidget(self._table)

        self._skipped_label = QLabel("")
        self._skipped_label.setObjectName("Muted")
        self._skipped_label.setWordWrap(True)

        table_card = Card()
        table_layout = QVBoxLayout(table_card)
        table_layout.setContentsMargins(18, 16, 18, 16)
        table_layout.setSpacing(10)
        table_layout.addWidget(self._progress_box)
        table_layout.addWidget(self._preview_stack, 1)
        table_layout.addWidget(self._skipped_label)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)
        layout.addLayout(top)
        layout.addWidget(controls_card)
        layout.addWidget(self._banner)
        layout.addWidget(table_card, 1)

        self._update_folder_label()
        self._sync_controls(busy=False)

    def _update_folder_label(self) -> None:
        self._folder.setText(f"Folder: {self._ctx.root}")

    def folder_changed_externally(self) -> None:
        """Reset stale preview when the active folder changes elsewhere."""
        self._update_folder_label()
        self._plan = None
        self._populate_table(None)
        self._banner.hide()

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Choose Folder to Organise", str(self._ctx.root)
        )
        if not chosen:
            return
        self._ctx.root = Path(chosen)
        self._update_folder_label()
        self._plan = None
        self._populate_table(None)
        self._banner.hide()
        self.folder_changed.emit()

    @Slot()
    def scan(self) -> None:
        if self._runner.running:
            return
        self._banner.hide()
        self._progress_box.show()
        self._progress_bar.setRange(0, 0)
        self._progress_label.setText("Scanning folder...")
        self._sync_controls(busy=True)
        self._runner.start(
            ScanPlanWorker(self._ctx.root, self._ctx.classifier),
            self._on_scan_done,
            self._on_task_error,
        )

    @Slot(object)
    def _on_scan_done(self, plan: OrganizePlan) -> None:
        self._progress_box.hide()
        self._plan = plan
        self._populate_table(plan)
        if not plan.items:
            self._show_banner("No loose files waiting to be organised in this folder.")
        else:
            blocked = sum(1 for i in plan.items if i.status is PlanStatus.BLOCKED)
            msg = f"Preview ready: {len(plan.executable)} file(s) ready to organise."
            if blocked:
                msg += f" ({blocked} blocked)"
            self._show_banner(msg)
        self._sync_controls(busy=False)

    def _populate_table(self, plan: OrganizePlan | None) -> None:
        self._building_table = True
        try:
            self._table.setRowCount(0)
            if plan is None:
                self._empty_label.setText(
                    "Click 'Scan Folder' to preview how files will be grouped.\n"
                    "Nothing on disk is moved until you confirm."
                )
                self._preview_stack.setCurrentIndex(0)
                self._skipped_label.setText("")
                self._skipped_label.setToolTip("")
                return
            if not plan.items:
                self._empty_label.setText("No loose files waiting to be organised in this folder.")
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
                self._table.setItem(row, 1, QTableWidgetItem(item.source.name))
                self._table.setItem(row, 2, QTableWidgetItem(format_size(item.size)))
                self._table.setItem(
                    row, 3, QTableWidgetItem(f"{category_icon(item.category)}  {item.category}")
                )
                dest_text = f"{item.category}/{item.destination.name}"
                if item.note:
                    dest_text += f" — {item.note}"
                self._table.setItem(row, 4, QTableWidgetItem(dest_text))

            if plan.skipped:
                preview_names = "\n".join(
                    f"{s.path.name}: {s.reason}" for s in plan.skipped[:25]
                )
                if len(plan.skipped) > 25:
                    preview_names += f"\n...and {len(plan.skipped) - 25} more"
                self._skipped_label.setText(
                    f"Skipped {len(plan.skipped)} protected/incomplete item(s) "
                    "(hover for details)."
                )
                self._skipped_label.setToolTip(preview_names)
            else:
                self._skipped_label.setText("No skipped items.")
                self._skipped_label.setToolTip("")
        finally:
            self._building_table = False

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
        try:
            state = Qt.CheckState.Checked if included else Qt.CheckState.Unchecked
            for row, entry in enumerate(self._plan.items):
                if entry.status is PlanStatus.BLOCKED:
                    continue
                entry.included = included
                cell = self._table.item(row, 0)
                if cell is not None:
                    cell.setCheckState(state)
        finally:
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

        self._banner.hide()
        self._progress_box.show()
        self._progress_bar.setRange(0, count)
        self._progress_bar.setValue(0)
        self._progress_label.setText("Starting...")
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
        self._progress_bar.setValue(current)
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
            self._show_banner(msg)
            self._sync_controls(busy=False)
            return

        parts = [f"{report.completed} moved"]
        if report.failed:
            parts.append(f"{report.failed} failed")
        if report.cancelled:
            parts.append("cancelled early")
        self._show_banner("Organisation finished: " + ", ".join(parts) + ".")
        self.organised.emit()
        self._plan = None
        self._populate_table(None)
        self._sync_controls(busy=False)

    @Slot(str)
    def _on_task_error(self, message: str) -> None:
        self._progress_box.hide()
        self._show_banner(message)
        self._sync_controls(busy=False)

    def _show_banner(self, text: str) -> None:
        self._banner.setText(text)
        self._banner.show()

    def _sync_controls(self, *, busy: bool) -> None:
        executable = len(self._plan.executable) if self._plan is not None else 0
        has_items = bool(self._plan and self._plan.items)
        self._browse_btn.setEnabled(not busy)
        self._scan_btn.setEnabled(not busy)
        self._dry_run_chk.setEnabled(not busy)
        self._select_all_btn.setEnabled(not busy and has_items)
        self._deselect_all_btn.setEnabled(not busy and has_items)
        self._organise_btn.setText(f"Organise ({executable})")
        self._organise_btn.setEnabled(not busy and executable > 0)
        self._cancel_btn.setEnabled(busy)
        if self._plan is None:
            self._selection_info.setText("Ready to scan")
        else:
            self._selection_info.setText(f"{executable} of {len(self._plan.items)} selected")

    def shutdown(self) -> None:
        """Stop background work when the window closes."""
        self._runner.shutdown()
