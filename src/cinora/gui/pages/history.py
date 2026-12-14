"""History page: browse organisation sessions and undo single files or whole sessions."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from PySide6.QtCore import Qt, Signal, Slot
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
from cinora.database.repositories import Movement, MovementStatus
from cinora.gui.dialogs.conflict_dialog import ask_conflict_resolution
from cinora.gui.pages.dashboard import describe_session
from cinora.gui.widgets.stat_card import Card
from cinora.services.history_manager import SessionSummary
from cinora.services.undo_manager import (
    ConflictResolution,
    SessionUndoReport,
    UndoResult,
    UndoStatus,
)
from cinora.utils.formatting import format_size
from cinora.workers.base import TaskRunner
from cinora.workers.undo_worker import UndoMovementWorker, UndoSessionWorker

log = logging.getLogger(__name__)


class HistoryPage(QWidget):
    """Displays recorded sessions and lets the user undo files or sessions."""

    history_changed = Signal()

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._runner = TaskRunner(self)
        self._sessions: list[SessionSummary] = []
        self._movements: list[Movement] = []
        self._selected_op_id: int | None = None

        title = QLabel("History")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Every file movement is journaled. Restore individual files or an entire session.")
        subtitle.setObjectName("Muted")
        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setObjectName("Secondary")
        self._refresh_btn.clicked.connect(self.refresh)

        heading = QVBoxLayout()
        heading.setSpacing(2)
        heading.addWidget(title)
        heading.addWidget(subtitle)
        top = QHBoxLayout()
        top.addLayout(heading, 1)
        top.addWidget(self._refresh_btn, 0, Qt.AlignmentFlag.AlignTop)

        self._banner = QLabel()
        self._banner.setObjectName("Banner")
        self._banner.setWordWrap(True)
        self._banner.hide()

        sessions_card = Card()
        sessions_layout = QVBoxLayout(sessions_card)
        sessions_layout.setContentsMargins(16, 14, 16, 14)
        sessions_layout.setSpacing(10)
        sessions_header = QHBoxLayout()
        sessions_title = QLabel("Sessions")
        sessions_title.setObjectName("CardTitle")
        self._undo_session_btn = QPushButton("Undo Session")
        self._undo_session_btn.clicked.connect(self._undo_selected_session)
        self._undo_session_btn.setEnabled(False)
        sessions_header.addWidget(sessions_title)
        sessions_header.addStretch(1)
        sessions_header.addWidget(self._undo_session_btn)

        self._session_list = QListWidget()
        self._session_list.currentRowChanged.connect(self._on_session_selected)
        self._sessions_empty = QLabel(
            "No organisation sessions recorded yet. Run the Organiser to get started."
        )
        self._sessions_empty.setObjectName("EmptyState")
        self._sessions_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._sessions_empty.setWordWrap(True)
        self._sessions_stack = QStackedWidget()
        self._sessions_stack.addWidget(self._sessions_empty)
        self._sessions_stack.addWidget(self._session_list)
        sessions_layout.addLayout(sessions_header)
        sessions_layout.addWidget(self._sessions_stack, 1)

        details_card = Card()
        details_layout = QVBoxLayout(details_card)
        details_layout.setContentsMargins(16, 14, 16, 14)
        details_layout.setSpacing(10)
        details_title = QLabel("Movements in Selected Session")
        details_title.setObjectName("CardTitle")
        details_layout.addWidget(details_title)

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(["File", "Moved To", "Size", "Status", "Action"])
        self._table.setAlternatingRowColors(True)
        self._table.setShowGrid(False)
        self._table.setWordWrap(False)
        self._table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(42)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(0, 155)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(2, 72)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(3, 108)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(4, 92)

        self._movements_empty = QLabel("Select a session above to inspect its file movements.")
        self._movements_empty.setObjectName("EmptyState")
        self._movements_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._movements_empty.setWordWrap(True)
        self._movements_stack = QStackedWidget()
        self._movements_stack.addWidget(self._movements_empty)
        self._movements_stack.addWidget(self._table)
        details_layout.addWidget(self._movements_stack, 1)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(sessions_card)
        splitter.addWidget(details_card)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)
        layout.addLayout(top)
        layout.addWidget(self._banner)
        layout.addWidget(splitter, 1)

    @Slot()
    def refresh(self) -> None:
        """Reload recent sessions while keeping selection if possible."""
        previous_id = self._selected_op_id
        try:
            self._sessions = self._ctx.history.list_sessions(limit=50)
        except Exception:  # noqa: BLE001
            log.exception("Failed to load sessions")
            self._show_banner("Could not load session history. See log file for details.")
            return

        self._session_list.blockSignals(True)
        self._session_list.clear()
        selected_row = -1
        for row, summary in enumerate(self._sessions):
            item = QListWidgetItem(describe_session(summary))
            item.setData(Qt.ItemDataRole.UserRole, summary.operation.id)
            self._session_list.addItem(item)
            if summary.operation.id == previous_id:
                selected_row = row
        if selected_row < 0 and self._sessions:
            selected_row = 0
        self._session_list.blockSignals(False)

        if selected_row >= 0:
            self._sessions_stack.setCurrentIndex(1)
            self._session_list.setCurrentRow(selected_row)
            self._on_session_selected(selected_row)
        else:
            self._sessions_stack.setCurrentIndex(0)
            self._selected_op_id = None
            self._movements = []
            self._populate_movements()
            self._sync_undo_session_btn()

    @Slot(int)
    def _on_session_selected(self, row: int) -> None:
        if row < 0 or row >= len(self._sessions):
            self._selected_op_id = None
            self._movements = []
            self._populate_movements()
            self._sync_undo_session_btn()
            return
        op_id = self._sessions[row].operation.id
        self._selected_op_id = op_id
        try:
            self._movements = self._ctx.history.session_movements(op_id)
        except Exception:  # noqa: BLE001
            log.exception("Failed to load movements for session %s", op_id)
            self._movements = []
        self._populate_movements()
        self._sync_undo_session_btn()

    def _populate_movements(self) -> None:
        self._table.setRowCount(len(self._movements))
        self._movements_stack.setCurrentIndex(1 if self._movements else 0)
        busy = self._runner.running
        for row, movement in enumerate(self._movements):
            name_item = QTableWidgetItem(movement.original_name)
            name_item.setToolTip(movement.original_name)
            self._table.setItem(row, 0, name_item)
            dest_display = movement.destination_path
            if movement.restored_path:
                dest_display = f"Restored -> {movement.restored_path}"
            elif movement.error:
                dest_display = f"{movement.destination_path} ({movement.error})"
            dest_item = QTableWidgetItem(dest_display)
            dest_item.setToolTip(dest_display)
            self._table.setItem(row, 1, dest_item)
            self._table.setItem(row, 2, QTableWidgetItem(format_size(movement.file_size)))
            self._table.setItem(row, 3, QTableWidgetItem(movement.status.value))

            if movement.status is MovementStatus.COMPLETED:
                btn = QPushButton("Undo")
                btn.setObjectName("CompactSecondary")
                btn.setMinimumWidth(72)
                btn.setEnabled(not busy)
                btn.clicked.connect(lambda _checked=False, mid=movement.id: self._undo_one(mid))
                holder = QWidget()
                holder_layout = QHBoxLayout(holder)
                holder_layout.setContentsMargins(6, 4, 6, 4)
                holder_layout.addWidget(btn)
                self._table.setCellWidget(row, 4, holder)
            else:
                self._table.removeCellWidget(row, 4)
                self._table.setItem(row, 4, QTableWidgetItem("—"))

    def _sync_undo_session_btn(self) -> None:
        has_undoable = any(m.status is MovementStatus.COMPLETED for m in self._movements)
        self._undo_session_btn.setEnabled(not self._runner.running and has_undoable)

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
        self._banner.hide()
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
            decision = ask_conflict_resolution(self, result.message)
            if decision is not None:
                self._undo_one(result.movement_id, decision)
            return
        self._show_banner(result.message)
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

        self._banner.hide()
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
        self._show_banner("Session undo complete: " + ", ".join(parts) + ".")
        if undone:
            self.history_changed.emit()
        self.refresh()

    @Slot(str)
    def _on_worker_error(self, message: str) -> None:
        self._set_busy(False)
        self._show_banner(message)

    def _show_banner(self, text: str) -> None:
        self._banner.setText(text)
        self._banner.show()

    def shutdown(self) -> None:
        self._runner.shutdown()
