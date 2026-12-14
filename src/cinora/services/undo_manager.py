"""Undo of individual movements and whole sessions. Never overwrites anything."""
from __future__ import annotations

import logging
import os
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from cinora.core.file_operations import move_file
from cinora.core.validator import is_regular_file
from cinora.database.repositories import (
    InvalidTransition, Movement, MovementRepository, MovementStatus)

log = logging.getLogger(__name__)


class ConflictResolution(str, Enum):
    """How to resolve an occupied original location. Overwriting is not an option."""

    RENAME = "rename"  # restore as 'name (1).ext'
    SKIP = "skip"  # leave the file where it is


class UndoStatus(str, Enum):
    UNDONE = "UNDONE"
    CONFLICT = "CONFLICT"  # original location occupied; caller must decide
    SKIPPED = "SKIPPED"
    FAILED = "FAILED"
    NOT_UNDOABLE = "NOT_UNDOABLE"


@dataclass(frozen=True)
class UndoResult:
    movement_id: int
    status: UndoStatus
    message: str = ""
    restored_path: Path | None = None


@dataclass
class SessionUndoReport:
    results: list[UndoResult] = field(default_factory=list)
    cancelled: bool = False

    def count(self, status: UndoStatus) -> int:
        return sum(1 for r in self.results if r.status is status)


Resolver = Callable[[Movement], ConflictResolution | None]


class UndoManager:
    """Restores moved files using the journal."""

    def __init__(self, movements: MovementRepository) -> None:
        self._movements = movements

    def undo_movement(self, movement_id: int,
                      resolution: ConflictResolution | None = None) -> UndoResult:
        """Undo one movement.

        Without ``resolution`` an occupied original location yields CONFLICT and
        changes nothing, so the caller can ask the user.
        """
        movement = self._movements.get(movement_id)
        if movement is None:
            return UndoResult(movement_id, UndoStatus.NOT_UNDOABLE, "Unknown movement.")
        if movement.status is not MovementStatus.COMPLETED:
            return UndoResult(movement_id, UndoStatus.NOT_UNDOABLE,
                              f"Only completed movements can be undone (status: {movement.status.value}).")

        current = Path(movement.destination_path)
        try:
            st = current.lstat()
        except OSError:
            return UndoResult(movement_id, UndoStatus.FAILED,
                              f"The file is no longer at {current}.")
        if not is_regular_file(st):
            return UndoResult(movement_id, UndoStatus.FAILED, "The moved item is not a regular file.")
        if st.st_size != movement.file_size:
            return UndoResult(movement_id, UndoStatus.FAILED,
                              "The file has changed since it was moved; it will not be restored automatically.")

        original = Path(movement.original_path)
        if os.path.lexists(original):
            if resolution is None:
                return UndoResult(movement_id, UndoStatus.CONFLICT,
                                  f"A file already exists at {original}.")
            if resolution is ConflictResolution.SKIP:
                return UndoResult(movement_id, UndoStatus.SKIPPED, "Left in place at your request.")

        try:
            self._movements.begin_undo(movement_id)
        except InvalidTransition:
            return UndoResult(movement_id, UndoStatus.NOT_UNDOABLE, "The movement changed; try again.")

        result = move_file(current, original.parent, filename=movement.original_name)
        try:
            if result.succeeded and result.destination is not None:
                self._movements.finish_undo(movement_id, result.destination)
                note = " (restored under a different name)" if result.renamed else ""
                return UndoResult(movement_id, UndoStatus.UNDONE, f"Restored{note}.", result.destination)
            self._movements.abort_undo(movement_id, result.error or "Restore failed.")
        except sqlite3.Error:
            log.exception("Could not record undo outcome for movement %s", movement_id)
            return UndoResult(movement_id, UndoStatus.FAILED,
                              "The file was handled but the history could not be updated; "
                              "restart Cinora to repair it.")
        return UndoResult(movement_id, UndoStatus.FAILED, result.error or "Restore failed.")

    def undo_session(self, operation_id: int, resolver: Resolver | None = None,
                     cancel: Callable[[], bool] | None = None) -> SessionUndoReport:
        """Undo all completed movements of a session, newest first.

        ``resolver`` is asked what to do for each conflict; without one,
        conflicts are reported and left untouched.
        """
        report = SessionUndoReport()
        todo = [m for m in self._movements.list_for_operation(operation_id)
                if m.status is MovementStatus.COMPLETED]
        for movement in reversed(todo):
            if cancel is not None and cancel():
                report.cancelled = True
                break
            result = self.undo_movement(movement.id)
            if result.status is UndoStatus.CONFLICT and resolver is not None:
                decision = resolver(movement)
                if decision is not None:
                    result = self.undo_movement(movement.id, decision)
            report.results.append(result)
        return report
