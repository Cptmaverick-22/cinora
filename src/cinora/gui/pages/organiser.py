"""Redesigned OrganiserPage matching AI Studio v2.1 with real plan & worker wiring."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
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
from cinora.gui.icons import get_category_pixmap, get_icon
from cinora.gui.theme import (
    SPACE_PAGE_X,
    SPACE_PAGE_Y,
    ThemePalette,
    get_category_color,
    get_palette,
)
from cinora.gui.widgets.badges import ToggleSwitch
from cinora.gui.widgets.card import Card
from cinora.gui.widgets.empty_state import EmptyState
from cinora.gui.widgets.loading import SmoothProgressBar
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
    toast_requested = Signal(str, str)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._palette: ThemePalette = get_palette("light")
        self._runner = TaskRunner(self)
        self._plan: OrganizePlan | None = None
        self._building_table = False
        self._status_filter = "all"

        root = QVBoxLayout(self)
        root.setContentsMargins(SPACE_PAGE_X, SPACE_PAGE_Y, SPACE_PAGE_X, SPACE_PAGE_Y)
        root.setSpacing(18)

        # Header
        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(6)
        title = QLabel("Organiser")
        title.setObjectName("PageTitle")
        self._folder_btn = QPushButton(str(ctx.root))
        self._folder_btn.setObjectName("FolderChip")
        self._folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._folder_btn.setToolTip("Open folder in Explorer")
        self._folder_btn.clicked.connect(lambda: _open_folder(self._ctx.root))
        title_col.addWidget(title)
        title_col.addWidget(self._folder_btn, 0, Qt.AlignmentFlag.AlignLeft)
        header.addLayout(title_col, 1)

        self._change_btn = QPushButton("  Change Folder")
        self._change_btn.setObjectName("SecondaryButton")
        self._change_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._change_btn.clicked.connect(self._choose_folder)
        header.addWidget(self._change_btn, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(header)

        # Unified Calm Toolbar Card
        self._toolbar_card = Card(padding=(16, 14, 16, 14))
        row1 = QHBoxLayout()
        row1.setSpacing(10)

        self._scan_btn = QPushButton("  Scan Folder")
        self._scan_btn.setObjectName("PrimaryButton")
        self._scan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._scan_btn.clicked.connect(self.scan)

        self._organise_btn = QPushButton("  Organise (0)")
        self._organise_btn.setObjectName("SecondaryButton")
        self._organise_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._organise_btn.setEnabled(False)
        self._organise_btn.clicked.connect(self._start_organise)

        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setObjectName("GhostDangerButton")
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.hide()
        self._cancel_btn.clicked.connect(self._runner.cancel)

        row1.addWidget(self._scan_btn)
        row1.addWidget(self._organise_btn)
        row1.addWidget(self._cancel_btn)
        row1.addStretch(1)

        dry_lbl = QLabel("Dry-run preview")
        dry_lbl.setStyleSheet("font-size: 13px;")
        self._dry_run_chk = ToggleSwitch(False)
        self._dry_run_chk.toggled.connect(lambda _c: self._sync_controls(busy=self._runner.running))
        row1.addWidget(dry_lbl)
        row1.addWidget(self._dry_run_chk)
        self._toolbar_card.content_layout().addLayout(row1)

        # Inline slim progress bar (hidden when idle)
        self._progress_wrap = QWidget()
        pl = QVBoxLayout(self._progress_wrap)
        pl.setContentsMargins(0, 4, 0, 0)
        pl.setSpacing(6)
        p_head = QHBoxLayout()
        self._progress_lbl = QLabel("Scanning folder…")
        self._progress_lbl.setObjectName("MutedText")
        self._progress_pct = QLabel("0%")
        self._progress_pct.setObjectName("MonoText")
        p_head.addWidget(self._progress_lbl)
        p_head.addStretch(1)
        p_head.addWidget(self._progress_pct)
        self.progress_bar = SmoothProgressBar()
        pl.addLayout(p_head)
        pl.addWidget(self.progress_bar)
        self._progress_wrap.hide()
        self._toolbar_card.content_layout().addWidget(self._progress_wrap)

        # Filter bar (shown once scan results are populated)
        self._filter_bar = QWidget()
        fl = QHBoxLayout(self._filter_bar)
        fl.setContentsMargins(0, 6, 0, 0)
        fl.setSpacing(10)

        self._filter_edit = QLineEdit()
        self._filter_edit.setPlaceholderText("Filter by name, type, or folder…")
        self._filter_edit.setClearButtonEnabled(True)
        self._filter_edit.setMinimumWidth(240)
        self._filter_edit.textChanged.connect(self._apply_filters)
        fl.addWidget(self._filter_edit)

        seg_frame = QFrame()
        seg_frame.setObjectName("SegmentGroup")
        sl = QHBoxLayout(seg_frame)
        sl.setContentsMargins(2, 2, 2, 2)
        sl.setSpacing(2)
        self._seg_buttons: dict[str, QPushButton] = {}
        for key, label in (("all", "All"), ("ready", "Ready"), ("excluded", "Excluded"), ("skipped", "Skipped")):
            b = QPushButton(label)
            b.setObjectName("SegmentButton")
            b.setCheckable(True)
            b.setChecked(key == "all")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, k=key: self._select_segment(k))
            sl.addWidget(b)
            self._seg_buttons[key] = b
        fl.addWidget(seg_frame)
        fl.addStretch(1)

        self._select_all_btn = QPushButton("Select all")
        self._select_all_btn.setObjectName("GhostButton")
        self._select_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._select_all_btn.clicked.connect(lambda: self._set_all_included(True))
        sep = QLabel("·")
        sep.setObjectName("MutedText")
        self._clear_btn = QPushButton("Clear")
        self._clear_btn.setObjectName("GhostButton")
        self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_btn.clicked.connect(lambda: self._set_all_included(False))
        fl.addWidget(self._select_all_btn)
        fl.addWidget(sep)
        fl.addWidget(self._clear_btn)
        self._filter_bar.hide()
        self._toolbar_card.content_layout().addWidget(self._filter_bar)
        root.addWidget(self._toolbar_card)

        # Main Surface (EmptyState OR Table)
        self._content_card = Card(padding=(0, 0, 0, 0))
        self.empty_state = EmptyState(
            "scan",
            "Ready to preview your folder",
            "Run a scan to inspect how loose top-level files will be grouped into category folders. Nothing moves until you confirm.",
            footnote="Zero overwrites · Active downloads skipped automatically",
        )

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(["", "File", "Destination folder", "Matched by", "Size"])
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(44)
        self._table.setShowGrid(False)
        self._table.setWordWrap(False)
        self._table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(0, 44)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(4, 96)
        self._table.itemChanged.connect(self._on_item_changed)

        # Keep index 0 = empty, index 1 = table for test compatibility.
        self._preview_stack = QStackedWidget()
        self._preview_stack.addWidget(self.empty_state)
        self._preview_stack.addWidget(self._table)
        self._content_card.content_layout().addWidget(self._preview_stack, 1)

        root.addWidget(self._content_card, 1)
        self.apply_palette(self._palette)
        self._sync_controls(busy=False)

    def apply_palette(self, p: ThemePalette) -> None:
        self._palette = p
        self._folder_btn.setIcon(get_icon("folder", p.accent, size=14))
        self._change_btn.setIcon(get_icon("folder", p.text_secondary, size=14))
        self._scan_btn.setIcon(get_icon("scan", "#FFFFFF", size=15))
        self._organise_btn.setIcon(
            get_icon("play", p.text_primary if self._organise_btn.isEnabled() else p.text_muted, size=13)
        )
        self._toolbar_card.apply_palette(p)
        self._content_card.apply_palette(p)
        self._dry_run_chk.apply_palette(p)
        self.progress_bar.apply_palette(p)
        self.empty_state.apply_palette(p)
        if self._plan is not None:
            self._populate_table(self._plan)

    def set_theme(self, mode: str) -> None:
        self.apply_palette(get_palette(mode))

    def _select_segment(self, key: str) -> None:
        self._status_filter = key
        for k, btn in self._seg_buttons.items():
            btn.setChecked(k == key)
        self._apply_filters()

    def folder_changed_externally(self) -> None:
        self._folder_btn.setText(str(self._ctx.root))
        self._plan = None
        self._filter_edit.clear()
        self._populate_table(None)
        self._sync_controls(busy=False)

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Choose Folder to Organise", str(self._ctx.root)
        )
        if not chosen:
            return
        self._ctx.root = Path(chosen)
        self._folder_btn.setText(chosen)
        self._plan = None
        self._filter_edit.clear()
        self._populate_table(None)
        self._sync_controls(busy=False)
        self.folder_changed.emit()

    @Slot()
    def scan(self) -> None:
        if self._runner.running:
            return
        self._progress_wrap.show()
        self._progress_lbl.setText("Scanning folder…")
        self._progress_pct.setText("…")
        self.progress_bar.setIndeterminate(True)
        self._sync_controls(busy=True)
        self._runner.start(
            ScanPlanWorker(self._ctx.root, self._ctx.classifier),
            self._on_scan_done,
            self._on_task_error,
        )

    @Slot(object)
    def _on_scan_done(self, plan: OrganizePlan) -> None:
        self._progress_wrap.hide()
        self.progress_bar.setIndeterminate(False)
        self._plan = plan
        self._status_filter = "all"
        for k, btn in self._seg_buttons.items():
            btn.setChecked(k == "all")
        self._populate_table(plan)
        total = len(plan.items) + len(plan.skipped)
        if total == 0:
            self.toast_requested.emit("No loose files waiting to be organised.", "info")
        else:
            self.toast_requested.emit(
                f"Found {len(plan.items)} file(s) to preview"
                + (f" ({len(plan.skipped)} skipped)." if plan.skipped else "."),
                "info",
            )
        self._sync_controls(busy=False)

    def _populate_table(self, plan: OrganizePlan | None) -> None:
        p = self._palette
        self._building_table = True
        self._table.setUpdatesEnabled(False)
        try:
            self._table.setRowCount(0)
            if plan is None:
                self.empty_state.set_content(
                    "Ready to preview your folder",
                    "Run a scan to inspect how loose top-level files will be grouped into category folders. Nothing moves until you confirm.",
                    "Zero overwrites · Active downloads skipped automatically",
                )
                self._preview_stack.setCurrentIndex(0)
                self._filter_bar.hide()
                return

            total_rows = len(plan.items) + len(plan.skipped)
            if total_rows == 0:
                self.empty_state.set_content(
                    "Everything is already tidy",
                    "No loose top-level files are waiting to be organised in this folder.",
                    "Subfolders and active downloads remain untouched",
                )
                self._preview_stack.setCurrentIndex(0)
                self._filter_bar.hide()
                return

            self._preview_stack.setCurrentIndex(1)
            self._filter_bar.show()
            self._table.setRowCount(total_rows)

            for row, item in enumerate(plan.items):
                is_blocked = item.status is PlanStatus.BLOCKED
                chk = QTableWidgetItem()
                chk.setData(Qt.ItemDataRole.UserRole, item.source)
                chk.setData(Qt.ItemDataRole.UserRole + 1, "blocked" if is_blocked else "item")
                if is_blocked:
                    chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable)
                    chk.setCheckState(Qt.CheckState.Unchecked)
                else:
                    chk.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                    chk.setCheckState(
                        Qt.CheckState.Checked if item.included else Qt.CheckState.Unchecked
                    )
                self._table.setItem(row, 0, chk)

                # File column (with inline amber rename notice if collision occurs)
                name_item = QTableWidgetItem("")
                name_item.setToolTip(str(item.source))
                self._table.setItem(row, 1, name_item)
                if item.status is PlanStatus.RENAME:
                    self._table.setRowHeight(row, 58)
                    cell = QWidget()
                    cell.setStyleSheet("background: transparent;")
                    vl = QVBoxLayout(cell)
                    vl.setContentsMargins(12, 8, 8, 8)
                    vl.setSpacing(3)
                    fn = QLabel(item.source.name)
                    fn.setStyleSheet(f"color: {p.text_primary}; font-size: 13px; font-weight: 500;")
                    note = QLabel(f"Renamed to {item.destination.name}")
                    note.setStyleSheet(
                        f'font-family: "Cascadia Mono", "Consolas", monospace; font-size: 11px; color: {p.warning};'
                    )
                    vl.addWidget(fn)
                    vl.addWidget(note)
                    self._table.setCellWidget(row, 1, cell)
                else:
                    name_item.setText(item.source.name)
                    self._table.removeCellWidget(row, 1)

                # Destination column (colored category icon + label)
                cat_color = p.danger if is_blocked else get_category_color(item.category, p.is_dark)
                dest_item = QTableWidgetItem("")
                dest_item.setToolTip(item.note or f"{item.category}/{item.destination.name}")
                self._table.setItem(row, 2, dest_item)
                dest_holder = QWidget()
                dest_holder.setStyleSheet("background: transparent;")
                dl = QHBoxLayout(dest_holder)
                dl.setContentsMargins(12, 0, 10, 0)
                dl.setSpacing(8)
                ic = QLabel()
                ic.setFixedSize(16, 16)
                ic.setPixmap(get_category_pixmap(item.category, cat_color, size=15))
                lbl = QLabel("Blocked" if is_blocked else item.category)
                lbl.setStyleSheet(f"color: {cat_color}; font-size: 13px; font-weight: 500;")
                dl.addWidget(ic)
                dl.addWidget(lbl)
                dl.addStretch(1)
                self._table.setCellWidget(row, 2, dest_holder)

                # Matched by column (mono extension or rule name)
                ext = item.source.suffix.lower() or "(no ext)"
                matched = item.rule_name if item.rule_name else ext
                match_item = QTableWidgetItem(matched)
                match_item.setForeground(QColor(p.text_muted if not item.rule_name else p.accent))
                self._table.setItem(row, 3, match_item)

                size_item = QTableWidgetItem(format_size(item.size))
                size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._table.setItem(row, 4, size_item)

            # Append skipped items cleanly as muted rows
            base_row = len(plan.items)
            muted_col = QColor(p.text_muted)
            for offset, sk in enumerate(plan.skipped):
                row = base_row + offset
                chk = QTableWidgetItem()
                chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable)
                chk.setCheckState(Qt.CheckState.Unchecked)
                chk.setData(Qt.ItemDataRole.UserRole + 1, "skipped")
                self._table.setItem(row, 0, chk)

                name_item = QTableWidgetItem(sk.path.name)
                name_item.setToolTip(str(sk.path))
                name_item.setForeground(muted_col)
                self._table.setItem(row, 1, name_item)

                dest_item = QTableWidgetItem("Skipped")
                dest_item.setForeground(muted_col)
                self._table.setItem(row, 2, dest_item)

                reason_item = QTableWidgetItem(sk.reason.capitalize())
                reason_item.setForeground(muted_col)
                self._table.setItem(row, 3, reason_item)

                try:
                    sz_text = format_size(sk.path.lstat().st_size)
                except OSError:
                    sz_text = "—"
                size_item = QTableWidgetItem(sz_text)
                size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                size_item.setForeground(muted_col)
                self._table.setItem(row, 4, size_item)
        finally:
            self._table.setUpdatesEnabled(True)
            self._building_table = False

        self._update_segment_counts()
        self._apply_filters()

    def _update_segment_counts(self) -> None:
        if self._plan is None:
            for k, lbl in (("all", "All"), ("ready", "Ready"), ("excluded", "Excluded"), ("skipped", "Skipped")):
                self._seg_buttons[k].setText(lbl)
            return
        ready = sum(1 for i in self._plan.items if i.included and i.status is not PlanStatus.BLOCKED)
        excluded = sum(1 for i in self._plan.items if not i.included or i.status is PlanStatus.BLOCKED)
        skipped = len(self._plan.skipped)
        total = len(self._plan.items) + skipped
        self._seg_buttons["all"].setText(f"All {total}")
        self._seg_buttons["ready"].setText(f"Ready {ready}")
        self._seg_buttons["excluded"].setText(f"Excluded {excluded}")
        self._seg_buttons["skipped"].setText(f"Skipped {skipped}")

    @Slot()
    def _apply_filters(self) -> None:
        needle = self._filter_edit.text().strip().lower()
        n_items = len(self._plan.items) if self._plan else 0
        for row in range(self._table.rowCount()):
            if row < n_items and self._plan is not None:
                entry = self._plan.items[row]
                kind = "ready" if (entry.included and entry.status is not PlanStatus.BLOCKED) else "excluded"
                hay = f"{entry.source.name} {entry.category} {entry.rule_name or ''} {entry.source.suffix}".lower()
            else:
                kind = "skipped"
                n_txt = self._table.item(row, 1).text() if self._table.item(row, 1) else ""
                r_txt = self._table.item(row, 3).text() if self._table.item(row, 3) else ""
                hay = f"{n_txt} skipped {r_txt}".lower()

            match_status = self._status_filter == "all" or self._status_filter == kind
            match_text = not needle or needle in hay
            self._table.setRowHidden(row, not (match_status and match_text))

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
        self._update_segment_counts()
        self._sync_controls(busy=self._runner.running)

    def _set_all_included(self, included: bool) -> None:
        if self._plan is None:
            return
        self._building_table = True
        self._table.setUpdatesEnabled(False)
        try:
            state = Qt.CheckState.Checked if included else Qt.CheckState.Unchecked
            for row, entry in enumerate(self._plan.items):
                if entry.status is PlanStatus.BLOCKED or self._table.isRowHidden(row):
                    continue
                entry.included = included
                cell = self._table.item(row, 0)
                if cell is not None:
                    cell.setCheckState(state)
        finally:
            self._table.setUpdatesEnabled(True)
            self._building_table = False
        self._update_segment_counts()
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

        self._progress_wrap.show()
        self.progress_bar.setIndeterminate(False)
        self.progress_bar.setValue(0, animate=False)
        self._progress_lbl.setText("Moving & verifying files…")
        self._progress_pct.setText("0%")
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
        pct = int(round((current / max(total, 1)) * 100))
        self.progress_bar.setValue(pct, animate=True)
        self._progress_pct.setText(f"{pct}%")
        self._progress_lbl.setText(f"{current}/{total} · {message}")

    @Slot(object)
    def _on_organise_done(self, outcome: OrganizeOutcome) -> None:
        self._progress_wrap.hide()
        report = outcome.report
        if outcome.dry_run:
            msg = f"Dry-run complete: {len(report.results)} file(s) would move. Nothing changed."
            if report.cancelled:
                msg += " (Cancelled early.)"
            self.toast_requested.emit(msg, "info")
            self._sync_controls(busy=False)
            return

        parts = [f"{report.completed} moved"]
        if report.failed:
            parts.append(f"{report.failed} failed")
        if report.cancelled:
            parts.append("cancelled early")
        tone = "warning" if (report.failed or report.cancelled) else "success"
        self.toast_requested.emit("Organisation finished: " + ", ".join(parts) + ".", tone)
        self.organised.emit()
        self._plan = None
        self._populate_table(None)
        self._sync_controls(busy=False)

    @Slot(str)
    def _on_task_error(self, message: str) -> None:
        self._progress_wrap.hide()
        self.progress_bar.setIndeterminate(False)
        self.toast_requested.emit(message, "error")
        self._sync_controls(busy=False)

    def _sync_controls(self, *, busy: bool) -> None:
        executable = len(self._plan.executable) if self._plan is not None else 0
        verb = "Simulate" if self._dry_run_chk.isChecked() else "Organise"
        self._change_btn.setEnabled(not busy)
        self._scan_btn.setEnabled(not busy)
        self._dry_run_chk.setEnabled(not busy)
        self._cancel_btn.setVisible(busy)
        self._organise_btn.setText(f"  {verb} ({executable})")
        enabled = not busy and executable > 0
        self._organise_btn.setEnabled(enabled)
        self._organise_btn.setIcon(
            get_icon("play", self._palette.text_primary if enabled else self._palette.text_muted, size=13)
        )

    def shutdown(self) -> None:
        self.progress_bar.stop()
        self._runner.shutdown()
