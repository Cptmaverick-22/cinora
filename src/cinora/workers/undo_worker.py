"""Background workers for undoing individual movements and whole sessions."""
from __future__ import annotations

from pathlib import Path

from cinora.database.connection import connect
from cinora.database.repositories import MovementRepository
from cinora.services.undo_manager import (
    ConflictResolution,
    SessionUndoReport,
    UndoManager,
    UndoResult,
)
from cinora.workers.base import Worker


class UndoMovementWorker(Worker):
    """Undoes a single file movement on a background thread."""

    def __init__(
        self,
        db_path: Path,
        movement_id: int,
        resolution: ConflictResolution | None = None,
    ) -> None:
        super().__init__()
        self._db_path = db_path
        self._movement_id = movement_id
        self._resolution = resolution

    def work(self) -> UndoResult:
        conn = connect(self._db_path)
        try:
            manager = UndoManager(MovementRepository(conn))
            return manager.undo_movement(self._movement_id, self._resolution)
        finally:
            conn.close()


class UndoSessionWorker(Worker):
    """Undoes all completed movements in a session on a background thread."""

    def __init__(
        self,
        db_path: Path,
        operation_id: int,
        resolution: ConflictResolution | None = None,
    ) -> None:
        super().__init__()
        self._db_path = db_path
        self._operation_id = operation_id
        self._resolution = resolution

    def work(self) -> SessionUndoReport:
        conn = connect(self._db_path)
        try:
            manager = UndoManager(MovementRepository(conn))
            resolver = (lambda _m: self._resolution) if self._resolution is not None else None
            return manager.undo_session(
                self._operation_id,
                resolver=resolver,
                cancel=self.is_cancelled,
            )
        finally:
            conn.close()
