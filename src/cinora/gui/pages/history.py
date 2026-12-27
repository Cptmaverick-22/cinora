"""History page: structured sessions, batched query loading & smooth undo."""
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
from cinora.database.repositories import Movement, MovementStatus, OperationMode
from cinora.gui.dialogs.conflict_dialog import ask_conflict_resolution
from cinora.gui.icons import get_icon, icon_pixmap
from cinora.gui.pages.dashboard import describe_session, session_badge_variant
from cinora.gui.theme import tokens_for
from cinora.gui.widgets.animations import ToastBanner
from cinora.gui.widgets.badges import StatusBadge
from cinora.gui.widgets.empty_state import EmptyStateWidget
from cinora.gui.widgets.loading import SpinnerWidget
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


def _movement_variant(status: MovementStatus) -> str:
    if status is MovementStatus.COMPLETED:
        return "success"
    if status is MovementStatus.UNDONE:
        return "info"
    if status in (MovementStatus.PENDING, MovementStatus.UNDO_PENDING):
        return "warning"
    return "danger"


class _SessionRow(QWidget):
    """Polished session row widget with mode icon, summary and status pill."""

    def __init__(self, summary: SessionSummary, theme: str) -> None:
        super().__init__()
        op = summary.operation
        t = tokens_for(theme)
        is_manual = op.mode is OperationMode.MANUAL

        icon_lbl = QLabel()
        icon_lbl.setFixedSize(28, 28)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setStyleSheet(
            f"background: {t['primary_soft'] if is_manual else t['info_bg']}; border-radius: 7px;"
        )
        icon_lbl.setPixmap(
            icon_pixmap("user" if is_manual else "bot", t["primary"] if is_manual else t["info"], size=14)
        )

        text_lbl = QLabel(describe_session(summary))
        text_lbl.setStyleSheet(f"color: {t['text']}; font-weight: 500;")
        text_lbl.setWordWrap(False)

        badge = StatusBadge(op.status.value.capitalize(), variant=session_badge_variant(op.status))
        badge.set_theme(theme)

        row = QHBoxLayout(self)
        row.setContentsMargins(8, 5, 8, 5)
        row.setSpacing(10)
        row.addWidget(icon_lbl)
        row.addWidget(text_lbl, 1)
        row.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)


class HistoryPage(QWidget):
    """Displays recorded sessions and lets the user undo files or whole sessions."""

    history_changed = Signal()

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._theme = "auto"
        self._runner = TaskRunner(self)
        self._sessions: list[SessionSummary] = []
        self._movements: list[Movement] = []
        self._selected_op_id: int | None = None
        self._dirty = True
        self._loaded_once = False

        title = QLabel("History")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Every file movement is journaled. Restore individual files or an entire session.")
        subtitle.setObjectName("Muted")

        self._spinner = SpinnerWidget(16)
        self._spinner.hide()
        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setObjectName("Secondary")
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.clicked.connect(self.refresh)

        heading = QVBoxLayout()
        heading.setSpacing(2)
        heading.addWidget(title)
        heading.addWidget(subtitle)
        right = QHBoxLayout()
        right.setSpacing(8)
        right.addWidget(self._spinner, 0, Qt.AlignmentFlag.AlignVCenter)
        right.addWidget(self._refresh_btn)

        top = QHBoxLayout()
        top.addLayout(heading, 1)
        top.addLayout(right)

        self._banner = ToastBanner()

        self._sessions_card = Card()
        sessions_layout = QVBoxLayout(self._sessions_card)
        sessions_layout.setContentsMargins(18, 15, 18, 15)
        sessions_layout.setSpacing(10)
        sessions_header = QHBoxLayout()
        sessions_title = QLabel("Sessions")
        sessions_title.setObjectName("CardTitle")
        self._undo_session_btn = QPushButton("Undo Session")
        self._undo_session_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._undo_session_btn.clicked.connect(self._undo_selected_session)
        self._undo_session_btn.setEnabled(False)
        sessions_header.addWidget(sessions_title)
        sessions_header.addStretch(1)
        sessions_header.addWidget(self._undo_session_btn)

        self._session_list = QListWidget()
        self._session_list.setSpacing(2)
        self._session_list.currentRowChanged.connect(self._on_session_selected)
        self._sessions_empty = EmptyStateWidget(
            "history",
            "No organisation sessions yet",
            "Every manual or automatic organisation run is journaled here with one-click undo.",
        )
        self._sessions_stack = QStackedWidget()
        self._sessions_stack.addWidget(self._sessions_empty)
        self._sessions_stack.addWidget(self._session_list)
        sessions_layout.addLayout(sessions_header)
        sessions_layout.addWidget(self._sessions_stack, 1)

        self._details_card = Card()
        details_layout = QVBoxLayout(self._details_card)
        details_layout.setContentsMargins(18, 15, 18, 15)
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
        self._table.verticalHeader().setDefaultSectionSize(44)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(0, 165)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(2, 76)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(3, 114)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(4, 96)

        self._movements_empty = EmptyStateWidget(
            "file_text",
            "Select a session to inspect movements",
            "Click any session above to review every file moved and restore individual files safely.",
        )
        self._movements_stack = QStackedWidget()
        self._movements_stack.addWidget(self._movements_empty)
        self._movements_stack.addWidget(self._table)
        details_layout.addWidget(self._movements_stack, 1)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self._sessions_card)
        splitter.addWidget(self._details_card)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(14)
        layout.addLayout(top)
        layout.addWidget(self._banner)
        layout.addWidget(splitter, 1)
        self._apply_icons()

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self._sessions_card.set_theme(theme)
        self._details_card.set_theme(theme)
        self._banner.set_theme(theme)
        self._spinner.set_theme(theme)
        self._sessions_empty.set_theme(theme)
        self._movements_empty.set_theme(theme)
        self._apply_icons()
        if self._sessions:
            self._render_sessions()
            self._populate_movements()

    def _apply_icons(self) -> None:
        t = tokens_for(self._theme)
        self._refresh_btn.setIcon(get_icon("refresh", t["text_secondary"], size=14))
        self._undo_session_btn.setIcon(get_icon("undo", "#FFFFFF", size=14))

    def mark_dirty(self) -> None:
        self._dirty = True

    def ensure_fresh(self) -> None:
        if self._dirty or not self._loaded_once:
            self.refresh()

    @Slot()
    def refresh(self) -> None:
        """Reload recent sessions (single batched SQL count query)."""
        previous_id = self._selected_op_id
        try:
            self._sessions = self._ctx.history.list_sessions(limit=50)
        except Exception:  # noqa: BLE001
            log.exception("Failed to load sessions")
            self._banner.show_message(
                "Could not load session history. See log file for details.", variant="error"
            )
            return

        self._dirty = False
        self._loaded_once = True
        self._render_sessions(preferred_id=previous_id)

    def _render_sessions(self, *, preferred_id: int | None = None) -> None:
        target_id = self._selected_op_id if preferred_id is None else preferred_id
        self._session_list.blockSignals(True)
        self._session_list.setUpdatesEnabled(False)
        try:
            self._session_list.clear()
            selected_row = -1
            for row, summary in enumerate(self._sessions):
                row_widget = _SessionRow(summary, self._theme)
                item = QListWidgetItem()
                item.setData(Qt.ItemDataRole.UserRole, summary.operation.id)
                item.setSizeHint(row_widget.sizeHint())
                self._session_list.addItem(item)
                self._session_list.setItemWidget(item, row_widget)
                if summary.operation.id == target_id:
                    selected_row = row
            if selected_row < 0 and self._sessions:
                selected_row = 0
        finally:
            self._session_list.setUpdatesEnabled(True)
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
        t = tokens_for(self._theme)
        self._movements_stack.setCurrentIndex(1 if self._movements else 0)
        busy = self._runner.running
        self._table.setUpdatesEnabled(False)
        try:
            self._table.setRowCount(len(self._movements))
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

                size_item = QTableWidgetItem(format_size(movement.file_size))
                size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._table.setItem(row, 2, size_item)

                badge = StatusBadge(
                    movement.status.value.replace("_", " ").capitalize(),
                    variant=_movement_variant(movement.status),
                )
                badge.set_theme(self._theme)
                badge_holder = QWidget()
                badge_holder.setStyleSheet("background: transparent;")
                badge_layout = QHBoxLayout(badge_holder)
                badge_layout.setContentsMargins(6, 0, 6, 0)
                badge_layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignCenter)
                self._table.setCellWidget(row, 3, badge_holder)
                self._table.setItem(row, 3, QTableWidgetItem(""))

                if movement.status is MovementStatus.COMPLETED:
                    btn = QPushButton("Undo")
                    btn.setObjectName("CompactSecondary")
                    btn.setIcon(get_icon("undo", t["text_secondary"], size=12))
                    btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    btn.setMinimumWidth(74)
                    btn.setEnabled(not busy)
                    btn.clicked.connect(lambda _checked=False, mid=movement.id: self._undo_one(mid))
                    holder = QWidget()
                    holder.setStyleSheet("background: transparent;")
                    holder_layout = QHBoxLayout(holder)
                    holder_layout.setContentsMargins(6, 4, 6, 4)
                    holder_layout.addWidget(btn)
                    self._table.setCellWidget(row, 4, holder)
                else:
                    self._table.removeCellWidget(row, 4)
                    dash = QTableWidgetItem("—")
                    dash.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self._table.setItem(row, 4, dash)
        finally:
            self._table.setUpdatesEnabled(True)

    def _sync_undo_session_btn(self) -> None:
        has_undoable = any(m.status is MovementStatus.COMPLETED for m in self._movements)
        self._undo_session_btn.setEnabled(not self._runner.running and has_undoable)

    def _set_busy(self, busy: bool) -> None:
        self._refresh_btn.setEnabled(not busy)
        self._session_list.setEnabled(not busy)
        self._spinner.setVisible(busy)
        self._sync_undo_session_btn()
        for row in range(self._table.rowCount()):
            widget = self._table.cellWidget(row, 4)
            if widget is not None:
                widget.setEnabled(not busy)

    def _undo_one(self, movement_id: int, resolution: ConflictResolution | None = None) -> None:
        if self._runner.running:
            return
        self._banner.dismiss()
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
            decision = ask_conflict_resolution(self, result.message, theme=self._theme)
            if decision is not None:
                self._undo_one(result.movement_id, decision)
            return
        variant = (
            "success"
            if result.status is UndoStatus.UNDONE
            else "warning"
            if result.status is UndoStatus.SKIPPED
            else "error"
        )
        self._banner.show_message(
            result.message,
            variant=variant,
            auto_hide_ms=5000 if variant == "success" else 0,
        )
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
                theme=self._theme,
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

        self._banner.dismiss()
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
        variant = "warning" if (skipped or failed) else "success"
        self._banner.show_message(
            "Session undo complete: " + ", ".join(parts) + ".",
            variant=variant,
            auto_hide_ms=6000 if variant == "success" else 0,
        )
        if undone:
            self.history_changed.emit()
        self.refresh()

    @Slot(str)
    def _on_worker_error(self, message: str) -> None:
        self._set_busy(False)
        self._banner.show_message(message, variant="error")

    def shutdown(self) -> None:
        self._spinner.stop()
        self._banner.stop_animations()
        self._runner.shutdown()
