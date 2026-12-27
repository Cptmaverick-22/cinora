"""Journal observer and history queries for organisation sessions."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from cinora.core.file_operations import MoveResult
from cinora.database.repositories import (
    Movement, MovementRepository, Operation, OperationMode, OperationRepository,
    OperationStatus)
from cinora.services.organizer import ExecutionReport, PlannedMove


class JournalObserver:
    """Writes each movement to the journal: PENDING before, outcome after.

    The PENDING row is committed before the file is touched, so a crash always
    leaves evidence for startup recovery.
    """

    def __init__(self, movements: MovementRepository, operation_id: int) -> None:
        self._movements = movements
        self._operation_id = operation_id
        self._ids: dict[object, int] = {}

    def before_move(self, item: PlannedMove) -> None:
        self._ids[item.source] = self._movements.add_pending(
            self._operation_id, item.source, item.destination, item.size)

    def after_move(self, item: PlannedMove, result: MoveResult) -> None:
        movement_id = self._ids.pop(item.source)
        if result.succeeded and result.destination is not None:
            self._movements.mark_completed(movement_id, result.destination)
        else:
            self._movements.mark_failed(movement_id, result.error or result.status.value)


@dataclass(frozen=True)
class Session:
    """An open organisation session."""

    operation_id: int
    observer: JournalObserver


@dataclass(frozen=True)
class SessionSummary:
    operation: Operation
    counts: dict[str, int]


class HistoryManager:
    """Starts/finishes sessions and answers history queries."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.operations = OperationRepository(conn)
        self.movements = MovementRepository(conn)

    def begin_session(self, mode: OperationMode) -> Session:
        operation_id = self.operations.create(mode)
        return Session(operation_id, JournalObserver(self.movements, operation_id))

    def finish_session(self, session: Session, report: ExecutionReport) -> OperationStatus:
        """Close the session with a status derived from the execution report."""
        if report.cancelled:
            status = OperationStatus.CANCELLED
        elif report.failed == 0:
            status = OperationStatus.COMPLETED
        elif report.completed == 0:
            status = OperationStatus.FAILED
        else:
            status = OperationStatus.PARTIAL
        self.operations.finish(session.operation_id, status)
        return status

    def list_sessions(self, limit: int = 50, offset: int = 0) -> list[SessionSummary]:
        """Newest first, with movement counts per status (single batched query)."""
        ops = self.operations.list_recent(limit, offset)
        counts_map = self.movements.counts_for_operations([op.id for op in ops])
        return [SessionSummary(op, counts_map.get(op.id, {})) for op in ops]

    def session_movements(self, operation_id: int) -> list[Movement]:
        return self.movements.list_for_operation(operation_id)
