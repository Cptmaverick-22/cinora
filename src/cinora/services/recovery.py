"""Startup recovery for journal entries left unfinished by a crash.

Run once at startup, before any new session. Recovery inspects the disk and
the journal and records what is provably true. It never moves, copies or
deletes any file, and never repeats an interrupted operation.
"""
from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path

from cinora.core.file_operations import candidate_names
from cinora.core.validator import PARTIAL_PREFIX, is_regular_file
from cinora.database.repositories import (
    Movement, MovementRepository, MovementStatus, OperationRepository, OperationStatus)

_MAX_CANDIDATES = 50


@dataclass(frozen=True)
class RecoveryAction:
    movement_id: int
    previous: MovementStatus
    new: MovementStatus
    message: str


@dataclass
class RecoveryReport:
    actions: list[RecoveryAction] = field(default_factory=list)
    interrupted_operations: list[int] = field(default_factory=list)
    leftover_partials: list[Path] = field(default_factory=list)  # reported, never deleted

    @property
    def needed_recovery(self) -> bool:
        return bool(self.actions or self.interrupted_operations)


def _matching_files(directory: Path, name: str, size: int) -> list[Path]:
    """Regular files named like ``name`` / ``name (n).ext`` with the given size."""
    found = []
    for candidate in islice((directory / n for n in candidate_names(name)), _MAX_CANDIDATES):
        try:
            st = candidate.lstat()
            if is_regular_file(st) and st.st_size == size:
                found.append(candidate)
        except OSError:
            continue
    return found


def _recover_pending(
    m: Movement,
    repo: MovementRepository,
    report: RecoveryReport,
    scanned_partial_dirs: set[Path],
) -> None:
    source, planned = Path(m.original_path), Path(m.destination_path)
    parent = planned.parent
    if parent not in scanned_partial_dirs:
        scanned_partial_dirs.add(parent)
        try:
            with os.scandir(parent) as entries:
                report.leftover_partials.extend(
                    Path(e.path) for e in entries if e.name.startswith(PARTIAL_PREFIX)
                )
        except OSError:
            pass
    if os.path.lexists(source):
        message = "Interrupted before completion; the original file is still in place."
        extra = _matching_files(planned.parent, m.original_name, m.file_size)
        if extra:
            message += f" A file of the same size exists at {extra[0]}; check whether it is a leftover copy."
        new = MovementStatus.FAILED
        repo.transition(m.id, MovementStatus.PENDING, new, error=message)
        report.actions.append(RecoveryAction(m.id, MovementStatus.PENDING, new, message))
        return
    matches = _matching_files(planned.parent, m.original_name, m.file_size)
    if len(matches) == 1:
        repo.transition(m.id, MovementStatus.PENDING, MovementStatus.COMPLETED,
                        destination_path=matches[0])
        report.actions.append(RecoveryAction(
            m.id, MovementStatus.PENDING, MovementStatus.COMPLETED,
            f"Move finished before the interruption; file found at {matches[0]}."))
        return
    message = ("Outcome unknown: the file is no longer at its original location and "
               + (f"several candidates exist in {planned.parent}." if matches
                  else f"was not found in {planned.parent}. Please search for it manually."))
    repo.transition(m.id, MovementStatus.PENDING, MovementStatus.FAILED, error=message)
    report.actions.append(RecoveryAction(m.id, MovementStatus.PENDING, MovementStatus.FAILED, message))


def _recover_undo_pending(m: Movement, repo: MovementRepository, report: RecoveryReport) -> None:
    moved_to, original = Path(m.destination_path), Path(m.original_path)
    at_moved = os.path.lexists(moved_to)
    restored = _matching_files(original.parent, m.original_name, m.file_size)
    prev = MovementStatus.UNDO_PENDING

    def done(new: MovementStatus, message: str, **kw: object) -> None:
        repo.transition(m.id, prev, new, error=None if new is MovementStatus.UNDONE else message, **kw)
        report.actions.append(RecoveryAction(m.id, prev, new, message))

    if at_moved and not restored:
        done(MovementStatus.COMPLETED, "Undo was interrupted; the file is still at its moved location.")
    elif not at_moved and len(restored) == 1:
        done(MovementStatus.UNDONE, f"Undo finished before the interruption; file is at {restored[0]}.",
             restored_path=restored[0])
    elif at_moved and restored:
        done(MovementStatus.COMPLETED,
             f"Undo was interrupted and files exist in both locations ({restored[0]} and {moved_to}); "
             "please verify manually.")
    else:
        done(MovementStatus.FAILED, "Undo was interrupted and the file could not be found in either location.")


def recover_incomplete(conn: sqlite3.Connection) -> RecoveryReport:
    """Resolve PENDING / UNDO_PENDING movements and mark RUNNING sessions INTERRUPTED."""
    report = RecoveryReport()
    movements, operations = MovementRepository(conn), OperationRepository(conn)
    scanned_partial_dirs: set[Path] = set()
    for m in movements.list_by_status(MovementStatus.PENDING):
        _recover_pending(m, movements, report, scanned_partial_dirs)
    for m in movements.list_by_status(MovementStatus.UNDO_PENDING):
        _recover_undo_pending(m, movements, report)
    for op in operations.list_by_status(OperationStatus.RUNNING):
        operations.finish(op.id, OperationStatus.INTERRUPTED)
        report.interrupted_operations.append(op.id)
    return report
