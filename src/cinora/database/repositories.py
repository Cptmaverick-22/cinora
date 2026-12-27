"""Typed access to operations, file movements and settings. Parameterised SQL only."""
from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path, PurePath

from cinora.database.connection import utc_now


class OperationMode(str, Enum):
    MANUAL = "MANUAL"
    AUTOMATIC = "AUTOMATIC"


class OperationStatus(str, Enum):
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"  # some files moved, some failed
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    INTERRUPTED = "INTERRUPTED"  # app stopped mid-session (set by recovery)


class MovementStatus(str, Enum):
    PENDING = "PENDING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    UNDO_PENDING = "UNDO_PENDING"
    UNDONE = "UNDONE"


_M = MovementStatus
ALLOWED_TRANSITIONS: dict[MovementStatus, frozenset[MovementStatus]] = {
    _M.PENDING: frozenset({_M.COMPLETED, _M.FAILED}),
    _M.COMPLETED: frozenset({_M.UNDO_PENDING}),
    _M.UNDO_PENDING: frozenset({_M.UNDONE, _M.COMPLETED, _M.FAILED}),
    _M.FAILED: frozenset(),
    _M.UNDONE: frozenset(),
}


class InvalidTransition(Exception):
    """The movement was not in the expected state (changed concurrently)."""


@dataclass(frozen=True)
class Operation:
    id: int
    started_at: str
    completed_at: str | None
    mode: OperationMode
    status: OperationStatus


@dataclass(frozen=True)
class Movement:
    id: int
    operation_id: int
    original_path: str
    destination_path: str
    original_name: str
    final_name: str
    file_size: int
    status: MovementStatus
    error: str | None
    restored_path: str | None
    timestamp: str
    updated_at: str


def _operation(row: sqlite3.Row) -> Operation:
    return Operation(row["id"], row["started_at"], row["completed_at"],
                     OperationMode(row["mode"]), OperationStatus(row["status"]))


def _movement(row: sqlite3.Row) -> Movement:
    return Movement(row["id"], row["operation_id"], row["original_path"],
                    row["destination_path"], row["original_name"], row["final_name"],
                    row["file_size"], MovementStatus(row["status"]), row["error"],
                    row["restored_path"], row["timestamp"], row["updated_at"])


class OperationRepository:
    """Organisation sessions."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def create(self, mode: OperationMode) -> int:
        cur = self._conn.execute(
            "INSERT INTO operations(started_at, mode, status) VALUES (?,?,?)",
            (utc_now(), mode.value, OperationStatus.RUNNING.value))
        return int(cur.lastrowid)

    def finish(self, operation_id: int, status: OperationStatus) -> None:
        self._conn.execute(
            "UPDATE operations SET status=?, completed_at=? WHERE id=?",
            (status.value, utc_now(), operation_id))

    def get(self, operation_id: int) -> Operation | None:
        row = self._conn.execute("SELECT * FROM operations WHERE id=?", (operation_id,)).fetchone()
        return _operation(row) if row else None

    def list_recent(self, limit: int = 50, offset: int = 0) -> list[Operation]:
        rows = self._conn.execute(
            "SELECT * FROM operations ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset)).fetchall()
        return [_operation(r) for r in rows]

    def list_by_status(self, status: OperationStatus) -> list[Operation]:
        rows = self._conn.execute(
            "SELECT * FROM operations WHERE status=? ORDER BY id", (status.value,)).fetchall()
        return [_operation(r) for r in rows]


class MovementRepository:
    """The operation journal: one row per file movement."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def add_pending(self, operation_id: int, original_path: Path | str,
                    planned_destination: Path | str, file_size: int) -> int:
        """Record intent BEFORE touching the file; committed immediately."""
        now = utc_now()
        cur = self._conn.execute(
            """INSERT INTO file_movements(operation_id, original_path, destination_path,
               original_name, final_name, file_size, status, error, restored_path,
               timestamp, updated_at) VALUES (?,?,?,?,?,?,?,NULL,NULL,?,?)""",
            (operation_id, str(original_path), str(planned_destination),
             PurePath(str(original_path)).name, PurePath(str(planned_destination)).name,
             file_size, MovementStatus.PENDING.value, now, now))
        return int(cur.lastrowid)

    def get(self, movement_id: int) -> Movement | None:
        row = self._conn.execute("SELECT * FROM file_movements WHERE id=?", (movement_id,)).fetchone()
        return _movement(row) if row else None

    def list_for_operation(self, operation_id: int) -> list[Movement]:
        rows = self._conn.execute(
            "SELECT * FROM file_movements WHERE operation_id=? ORDER BY id", (operation_id,)).fetchall()
        return [_movement(r) for r in rows]

    def list_by_status(self, status: MovementStatus) -> list[Movement]:
        rows = self._conn.execute(
            "SELECT * FROM file_movements WHERE status=? ORDER BY id", (status.value,)).fetchall()
        return [_movement(r) for r in rows]

    def counts_for_operation(self, operation_id: int) -> dict[str, int]:
        rows = self._conn.execute(
            "SELECT status, COUNT(*) AS n FROM file_movements WHERE operation_id=? GROUP BY status",
            (operation_id,)).fetchall()
        return {r["status"]: r["n"] for r in rows}

    def counts_for_operations(self, operation_ids: Sequence[int]) -> dict[int, dict[str, int]]:
        """Return ``{operation_id: {status: count}}`` in a single SQL query."""
        ids = [int(op_id) for op_id in operation_ids]
        if not ids:
            return {}
        placeholders = ",".join("?" for _ in ids)
        rows = self._conn.execute(
            f"SELECT operation_id, status, COUNT(*) AS n FROM file_movements "
            f"WHERE operation_id IN ({placeholders}) GROUP BY operation_id, status",
            ids,
        ).fetchall()
        grouped: dict[int, dict[str, int]] = {op_id: {} for op_id in ids}
        for row in rows:
            grouped[int(row["operation_id"])][row["status"]] = int(row["n"])
        return grouped

    def transition(self, movement_id: int, expected: MovementStatus, new: MovementStatus, *,
                   destination_path: Path | str | None = None,
                   restored_path: Path | str | None = None,
                   error: str | None = None) -> None:
        """Compare-and-set state change. ``error`` is overwritten (None clears it)."""
        if new not in ALLOWED_TRANSITIONS[expected]:
            raise ValueError(f"Illegal transition {expected.value} -> {new.value}")
        sets, params = ["status=?", "updated_at=?", "error=?"], [new.value, utc_now(), error]
        if destination_path is not None:
            sets += ["destination_path=?", "final_name=?"]
            params += [str(destination_path), PurePath(str(destination_path)).name]
        if restored_path is not None:
            sets.append("restored_path=?")
            params.append(str(restored_path))
        params += [movement_id, expected.value]
        cur = self._conn.execute(
            f"UPDATE file_movements SET {', '.join(sets)} WHERE id=? AND status=?", params)
        if cur.rowcount == 0:
            raise InvalidTransition(f"Movement {movement_id} is not {expected.value}.")

    # Convenience wrappers -------------------------------------------------
    def mark_completed(self, movement_id: int, final_path: Path | str) -> None:
        self.transition(movement_id, _M.PENDING, _M.COMPLETED, destination_path=final_path)

    def mark_failed(self, movement_id: int, error: str) -> None:
        self.transition(movement_id, _M.PENDING, _M.FAILED, error=error)

    def begin_undo(self, movement_id: int) -> None:
        self.transition(movement_id, _M.COMPLETED, _M.UNDO_PENDING)

    def finish_undo(self, movement_id: int, restored_path: Path | str) -> None:
        self.transition(movement_id, _M.UNDO_PENDING, _M.UNDONE, restored_path=restored_path)

    def abort_undo(self, movement_id: int, error: str) -> None:
        self.transition(movement_id, _M.UNDO_PENDING, _M.COMPLETED, error=error)


class SettingsRepository:
    """Key/value settings."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def get(self, key: str, default: str | None = None) -> str | None:
        row = self._conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set(self, key: str, value: str) -> None:
        self._conn.execute(
            "INSERT INTO settings(key, value) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def all(self) -> dict[str, str]:
        return {r["key"]: r["value"] for r in self._conn.execute("SELECT key, value FROM settings")}
