"""Redesigned HistoryPage matching AI Studio v2.1 — relative paths & unboxed StatusLabel."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cinora.context import AppContext
from cinora.database.repositories import Movement, MovementStatus, OperationMode
from cinora.gui.dialogs.conflict_dialog import ask_conflict_resolution
from cinora.gui.icons import get_icon, render_pixmap
from cinora.gui.pages.dashboard import session_status_display
from cinora.gui.theme import SPACE_PAGE_X, SPACE_PAGE_Y, ThemePalette, get_palette
from cinora.gui.widgets.badges import StatusLabel
from cinora.gui.widgets.card import Card
from cinora.gui.widgets.empty_state import EmptyState
from cinora.services.history_manager import SessionSummary
from cinora.services.undo_manager import (
    ConflictResolution,
    SessionUndoReport,
    UndoResult,
    UndoStatus,
)
from cinora.utils.formatting import format_local_time, format_size
from cinora.workers.base import TaskRunner
from cinora.workers.undo_worker import UndoMovementWorker, UndoSessionWorker

log = logging.getLogger(__name__)


def _relative_display(path_str: str, root: Path) -> str:
    try:
        return str(Path(path_str).relative_to(root))
    except ValueError:
        return path_str


def _movement_status_display(status: MovementStatus) -> tuple[str, str]:
    if status is MovementStatus.COMPLETED:
        return ("Completed", "success")
    if status is MovementStatus.UNDONE:
        return ("Undone", "neutral")
    if status in (MovementStatus.PENDING, MovementStatus.UNDO_PENDING):
        return (status.value.replace("_", " ").title(), "warning")
    return ("Failed", "danger")


class _SessionRow(QWidget):
    def __init__(self, summary: SessionSummary, p: ThemePalette, *, selected: bool = False) -> None:
        super().__init__()
        op, counts = summary.operation, summary.counts
        is_auto = op.mode is OperationMode.AUTOMATIC
        moved = counts.get("COMPLETED", 0) + counts.get("UNDONE", 0) + counts.get("UNDO_PENDING", 0)
        undone = counts.get("UNDONE", 0)
        failed = counts.get("FAILED", 0)

        icon_lbl = QLabel()
        icon_lbl.setFixedSize(34, 34)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if selected:
            icon_lbl.setStyleSheet(f"background-color: {p.accent}; border-radius: 8px;")
            icon_lbl.setPixmap(render_pixmap("activity" if is_auto else "folder_check", "#FFFFFF", size=16))
        else:
            icon_lbl.setStyleSheet(f"background-color: {p.surface_subtle}; border-radius: 8px;")
            icon_lbl.setPixmap(render_pixmap("activity" if is_auto else "folder_check", p.text_muted, size=16))

        top_line = QHBoxLayout()
        top_line.setSpacing(8)
        sess_lbl = QLabel(f"Session #{op.id}")
        sess_lbl.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {p.text_primary};")
        mode_lbl = QLabel("Auto-Monitor" if is_auto else "Manual")
        mode_lbl.setStyleSheet(f"font-size: 12px; color: {p.text_muted};")
        top_line.addWidget(sess_lbl)
        top_line.addWidget(mode_lbl)
        top_line.addStretch(1)

        details = [format_local_time(op.started_at), f"{moved} moved"]
        if undone:
            details.append(f"{undone} undone")
        if failed:
            details.append(f"{failed} failed")
        sub_lbl = QLabel("  ·  ".join(details))
        sub_lbl.setStyleSheet(
            f'font-family: "Cascadia Mono", "Consolas", monospace; font-size: 11.5px; color: {p.text_muted};'
        )

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)
        text_col.addLayout(top_line)
        text_col.addWidget(sub_lbl)

        st_text, st_tone = session_status_display(summary)
        status = StatusLabel(st_text, st_tone)
        status.apply_palette(p)

        hl = QHBoxLayout(self)
        hl.setContentsMargins(12, 8, 12, 8)
        hl.setSpacing(12)
        hl.addWidget(icon_lbl)
        hl.addLayout(text_col, 1)
        hl.addWidget(status, 0, Qt.AlignmentFlag.AlignVCenter)


class HistoryPage(QWidget):
    """Displays recorded sessions and lets the user undo files or whole sessions."""

    history_changed = Signal()
    toast_requested = Signal(str, str)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._palette: ThemePalette = get_palette("light")
        self._runner = TaskRunner(self)
        self._sessions: list[SessionSummary] = []
        self._movements: list[Movement] = []
        self._selected_op_id: int | None = None
        self._dirty = True
        self._loaded_once = False

        root = QVBoxLayout(self)
        root.setContentsMargins(SPACE_PAGE_X, SPACE_PAGE_Y, SPACE_PAGE_X, SPACE_PAGE_Y)
        root.setSpacing(18)

        # Header
        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        title = QLabel("History")
        title.setObjectName("PageTitle")
        sub = QLabel("Every file move is journaled before touching disk. Restore individual files or an entire session.")
        sub.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(sub)
        header.addLayout(title_col, 1)

        self._refresh_btn = QPushButton("  Refresh")
        self._refresh_btn.setObjectName("SecondaryButton")
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.clicked.connect(self.refresh)
        header.addWidget(self._refresh_btn, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(header)

        # Sessions Card
        self._sessions_card = Card(padding=(0, 0, 0, 0))
        sh = QHBoxLayout()
        sh.setContentsMargins(20, 14, 20, 12)
        s_title = QLabel("Sessions")
        s_title.setObjectName("SectionTitle")
        self._undo_session_btn = QPushButton("  Undo Session")
        self._undo_session_btn.setObjectName("PrimaryButton")
        self._undo_session_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._undo_session_btn.setEnabled(False)
        self._undo_session_btn.clicked.connect(self._undo_selected_session)
        sh.addWidget(s_title)
        sh.addStretch(1)
        sh.addWidget(self._undo_session_btn)
        self._sessions_card.content_layout().addLayout(sh)

        self._session_list = QListWidget()
        self._session_list.setMinimumHeight(180)
        self._session_list.setSpacing(2)
        self._session_list.currentRowChanged.connect(self._on_session_selected)

        self._sessions_empty = EmptyState(
            "history",
            "No organisation sessions yet",
            "Every manual or automatic organisation run is journaled here with one-click undo.",
            compact=True,
        )
        self._sessions_stack = QStackedWidget()
        self._sessions_stack.addWidget(self._sessions_empty)
        self._sessions_stack.addWidget(self._session_list)
        self._sessions_card.content_layout().addWidget(self._sessions_stack, 1)

        # Movements Card
        self._movements_card = Card(padding=(0, 0, 0, 0))
        mh = QHBoxLayout()
        mh.setContentsMargins(20, 14, 20, 12)
        self._mov_title = QLabel("Movements in Selected Session")
        self._mov_title.setObjectName("SectionTitle")
        self._mov_count = QLabel("")
        self._mov_count.setObjectName("MonoText")
        mh.addWidget(self._mov_title)
        mh.addStretch(1)
        mh.addWidget(self._mov_count)
        self._movements_card.content_layout().addLayout(mh)

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(["File", "Moved to", "Size", "Status", "Action"])
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(48)
        self._table.setShowGrid(False)
        self._table.setWordWrap(False)
        self._table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(0, 185)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(2, 92)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(3, 134)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(4, 118)

        self._movements_empty = EmptyState(
            "folder",
            "Select a session above",
            "Choose a session to inspect every file movement and undo individual files safely.",
            compact=True,
        )
        self._movements_stack = QStackedWidget()
        self._movements_stack.addWidget(self._movements_empty)
        self._movements_stack.addWidget(self._table)
        self._movements_card.content_layout().addWidget(self._movements_stack, 1)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self._sessions_card)
        splitter.addWidget(self._movements_card)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        splitter.setHandleWidth(12)
        root.addWidget(splitter, 1)

        self.apply_palette(self._palette)

    def apply_palette(self, p: ThemePalette) -> None:
        self._palette = p
        self._refresh_btn.setIcon(get_icon("refresh", p.text_secondary, size=14))
        self._undo_session_btn.setIcon(
            get_icon("undo", "#FFFFFF" if self._undo_session_btn.isEnabled() else p.text_muted, size=14)
        )
        self._session_list.setStyleSheet(
            "QListWidget { background: transparent; border: none; outline: none; padding: 0 10px 10px 10px; }"
            "QListWidget::item { border-radius: 9px; margin: 1px 0; border: none; }"
            f"QListWidget::item:selected {{ background-color: {p.surface_selected}; color: {p.text_primary}; }}"
            f"QListWidget::item:hover {{ background-color: {p.surface_hover}; }}"
        )
        self._sessions_card.apply_palette(p)
        self._movements_card.apply_palette(p)
        self._sessions_empty.apply_palette(p)
        self._movements_empty.apply_palette(p)
        if self._sessions:
            self._render_sessions(preferred_id=self._selected_op_id)

    def set_theme(self, mode: str) -> None:
        self.apply_palette(get_palette(mode))

    def mark_dirty(self) -> None:
        self._dirty = True

    def ensure_fresh(self) -> None:
        if self._dirty or not self._loaded_once:
            self.refresh()

    def select_operation(self, operation_id: int) -> None:
        self._selected_op_id = operation_id
        self.refresh()

    @Slot()
    def refresh(self) -> None:
        previous_id = self._selected_op_id
        try:
            self._sessions = self._ctx.history.list_sessions(limit=50)
        except Exception:  # noqa: BLE001
            log.exception("Failed to load sessions")
            self.toast_requested.emit("Could not load session history. See log file.", "error")
            return
        self._dirty = False
        self._loaded_once = True
        self._render_sessions(preferred_id=previous_id)

    def _render_sessions(self, *, preferred_id: int | None = None) -> None:
        p = self._palette
        target_id = self._selected_op_id if preferred_id is None else preferred_id
        self._session_list.blockSignals(True)
        self._session_list.setUpdatesEnabled(False)
        try:
            self._session_list.clear()
            selected_row = -1
            for row, summary in enumerate(self._sessions):
                if summary.operation.id == target_id:
                    selected_row = row
            if selected_row < 0 and self._sessions:
                selected_row = 0

            for row, summary in enumerate(self._sessions):
                rw = _SessionRow(summary, p, selected=(row == selected_row))
                item = QListWidgetItem()
                item.setData(Qt.ItemDataRole.UserRole, summary.operation.id)
                item.setSizeHint(rw.sizeHint())
                self._session_list.addItem(item)
                self._session_list.setItemWidget(item, rw)
        finally:
            self._session_list.setUpdatesEnabled(True)
            self._session_list.blockSignals(False)

        if selected_row >= 0:
            self._sessions_stack.setCurrentIndex(1)
            self._session_list.setCurrentRow(selected_row)
            self._on_session_selected(selected_row, refresh_icons=False)
        else:
            self._sessions_stack.setCurrentIndex(0)
            self._selected_op_id = None
            self._movements = []
            self._populate_movements()
            self._sync_undo_session_btn()

    @Slot(int)
    def _on_session_selected(self, row: int, *, refresh_icons: bool = True) -> None:
        if row < 0 or row >= len(self._sessions):
            self._selected_op_id = None
            self._movements = []
            self._populate_movements()
            self._sync_undo_session_btn()
            return
        op_id = self._sessions[row].operation.id
        self._selected_op_id = op_id
        if refresh_icons:
            for r, summary in enumerate(self._sessions):
                item = self._session_list.item(r)
                if item is not None:
                    self._session_list.setItemWidget(
                        item, _SessionRow(summary, self._palette, selected=(r == row))
                    )
        try:
            self._movements = self._ctx.history.session_movements(op_id)
        except Exception:  # noqa: BLE001
            log.exception("Failed to load movements for session %s", op_id)
            self._movements = []
        self._populate_movements()
        self._sync_undo_session_btn()

    def _populate_movements(self) -> None:
        p = self._palette
        if self._selected_op_id is not None:
            self._mov_title.setText(f"Movements in Session #{self._selected_op_id}")
            self._mov_count.setText(f"{len(self._movements)} shown")
        else:
            self._mov_title.setText("Movements in Selected Session")
            self._mov_count.setText("")

        self._movements_stack.setCurrentIndex(1 if self._movements else 0)
        busy = self._runner.running
        self._table.setUpdatesEnabled(False)
        try:
            for old_row in range(self._table.rowCount()):
                for old_col in (3, 4):
                    old_w = self._table.cellWidget(old_row, old_col)
                    if old_w is not None:
                        old_w.hide()
                        self._table.removeCellWidget(old_row, old_col)
                        old_w.setParent(None)
                        old_w.deleteLater()
            self._table.clearContents()
            self._table.setRowCount(len(self._movements))
            for row, movement in enumerate(self._movements):
                name_item = QTableWidgetItem(movement.original_name)
                name_item.setToolTip(movement.original_path)
                self._table.setItem(row, 0, name_item)

                rel_dest = _relative_display(movement.destination_path, self._ctx.root)
                if movement.restored_path:
                    rel_rest = _relative_display(movement.restored_path, self._ctx.root)
                    dest_display = f"Restored → {rel_rest}"
                    dest_tip = f"Restored to {movement.restored_path}"
                elif movement.error:
                    dest_display = f"{rel_dest} ({movement.error})"
                    dest_tip = f"{movement.destination_path}\n{movement.error}"
                else:
                    dest_display = rel_dest
                    dest_tip = movement.destination_path
                dest_item = QTableWidgetItem(dest_display)
                dest_item.setToolTip(dest_tip)
                dest_item.setForeground(QColor(p.text_muted))
                self._table.setItem(row, 1, dest_item)

                size_item = QTableWidgetItem(format_size(movement.file_size))
                size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._table.setItem(row, 2, size_item)

                st_text, st_tone = _movement_status_display(movement.status)
                st_widget = StatusLabel(st_text, st_tone)
                st_widget.apply_palette(p)
                st_holder = QWidget()
                st_holder.setStyleSheet("background: transparent;")
                sl = QHBoxLayout(st_holder)
                sl.setContentsMargins(10, 0, 8, 0)
                sl.addWidget(st_widget, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                self._table.setItem(row, 3, QTableWidgetItem(""))
                self._table.setCellWidget(row, 3, st_holder)

                if movement.status is MovementStatus.COMPLETED:
                    btn = QPushButton("  Undo")
                    btn.setObjectName("TableActionButton")
                    btn.setIcon(get_icon("undo", p.text_secondary, size=12))
                    btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    btn.setMinimumWidth(82)
                    btn.setEnabled(not busy)
                    btn.clicked.connect(lambda _c=False, mid=movement.id: self._undo_one(mid))
                    holder = QWidget()
                    holder.setStyleSheet("background: transparent;")
                    hl = QHBoxLayout(holder)
                    hl.setContentsMargins(6, 0, 10, 0)
                    hl.addWidget(btn, 0, Qt.AlignmentFlag.AlignCenter)
                    self._table.setItem(row, 4, QTableWidgetItem(""))
                    self._table.setCellWidget(row, 4, holder)
                else:
                    dash = QTableWidgetItem("—")
                    dash.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    dash.setForeground(QColor(p.text_muted))
                    self._table.setItem(row, 4, dash)
        finally:
            self._table.setUpdatesEnabled(True)
            self._table.updateGeometries()
            self._table.viewport().update()

    def _sync_undo_session_btn(self) -> None:
        has_undoable = any(m.status is MovementStatus.COMPLETED for m in self._movements)
        enabled = not self._runner.running and has_undoable
        self._undo_session_btn.setEnabled(enabled)
        self._undo_session_btn.setIcon(
            get_icon("undo", "#FFFFFF" if enabled else self._palette.text_muted, size=14)
        )

    def _set_busy(self, busy: bool) -> None:
        self._refresh_btn.setEnabled(not busy)
        self._session_list.setEnabled(not busy)
        self._sync_undo_session_btn()
        for row in range(self._table.rowCount()):
            widget = self._table.cellWidget(row, 4)
            if widget is not None:
                widget.setEnabled(not busy)

    def _undo_one(self, movement_id: int, resolution: ConflictResolution | None = None) -> None:
        if self._runner.running:
            return
        self._set_busy(True)
        self._runner.start(
            UndoMovementWorker(self._ctx.paths.db_file, movement_id, resolution),
            self._on_undo_one_done,
            self._on_worker_error,
        )

    @Slot(object)
    def _on_undo_one_done(self, result: UndoResult) -> None:
        self._set_busy(False)
        if result.status is UndoStatus.CONFLICT:
            mov = next((m for m in self._movements if m.id == result.movement_id), None)
            orig_name = mov.original_name if mov else ""
            renamed_name = ""
            if mov:
                p = Path(mov.original_name)
                renamed_name = f"{p.stem} (1){p.suffix}"
            decision = ask_conflict_resolution(
                self,
                result.message,
                original_name=orig_name,
                renamed_name=renamed_name,
                theme=self._palette.name,
            )
            if decision is not None:
                self._undo_one(result.movement_id, decision)
            return
        tone = (
            "success"
            if result.status is UndoStatus.UNDONE
            else "warning"
            if result.status is UndoStatus.SKIPPED
            else "error"
        )
        self.toast_requested.emit(result.message, tone)
        if result.status is UndoStatus.UNDONE:
            self.history_changed.emit()
        self.refresh()

    def _undo_selected_session(self) -> None:
        if self._runner.running or self._selected_op_id is None:
            return
        undoable = [m for m in self._movements if m.status is MovementStatus.COMPLETED]
        if not undoable:
            return

        conflicts = [m for m in undoable if os.path.lexists(Path(m.original_path))]
        resolution: ConflictResolution | None = None
        if conflicts:
            resolution = ask_conflict_resolution(
                self,
                f"{len(conflicts)} of {len(undoable)} file(s) already have a file at their original location.",
                title="Session Undo Conflicts",
                rename_label="Rename Conflicts",
                skip_label="Skip Conflicts",
                theme=self._palette.name,
            )
            if resolution is None:
                return
        else:
            answer = QMessageBox.question(
                self,
                "Undo Session",
                f"Restore {len(undoable)} moved file(s) back to their original locations?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        self._set_busy(True)
        self._runner.start(
            UndoSessionWorker(self._ctx.paths.db_file, self._selected_op_id, resolution),
            self._on_undo_session_done,
            self._on_worker_error,
        )

    @Slot(object)
    def _on_undo_session_done(self, report: SessionUndoReport) -> None:
        self._set_busy(False)
        undone = report.count(UndoStatus.UNDONE)
        skipped = report.count(UndoStatus.SKIPPED)
        failed = report.count(UndoStatus.FAILED)
        parts = [f"{undone} restored"]
        if skipped:
            parts.append(f"{skipped} skipped")
        if failed:
            parts.append(f"{failed} failed")
        tone = "warning" if (skipped or failed) else "success"
        self.toast_requested.emit("Session undo complete: " + ", ".join(parts) + ".", tone)
        if undone:
            self.history_changed.emit()
        self.refresh()

    @Slot(str)
    def _on_worker_error(self, message: str) -> None:
        self._set_busy(False)
        self.toast_requested.emit(message, "error")

    def shutdown(self) -> None:
        self._runner.shutdown()
