import os

from cinora.database.repositories import (
    MovementRepository, MovementStatus, OperationMode, OperationRepository, OperationStatus)
from cinora.services.history_manager import HistoryManager, JournalObserver
from cinora.services.organizer import build_plan, execute_plan
from cinora.services.recovery import recover_incomplete
from cinora.services.undo_manager import UndoManager, UndoStatus
from cinora.core.validator import PARTIAL_PREFIX
from conftest import make_file


def pending(db, original, planned, size):
    op = OperationRepository(db).create(OperationMode.MANUAL)
    repo = MovementRepository(db)
    return repo, repo.add_pending(op, original, planned, size), op


def test_source_still_present_is_marked_failed_and_nothing_touched(db, tmp_path):
    src = make_file(tmp_path / "a.pdf", b"abc")
    repo, mid, op = pending(db, src, tmp_path / "Documents" / "a.pdf", 3)
    report = recover_incomplete(db)
    row = repo.get(mid)
    assert row.status is MovementStatus.FAILED and "still in place" in row.error
    assert src.read_bytes() == b"abc"
    assert report.interrupted_operations == [op]
    assert OperationRepository(db).get(op).status is OperationStatus.INTERRUPTED


def test_pending_with_leftover_copy_reports_but_deletes_nothing(db, tmp_path):
    src = make_file(tmp_path / "a.pdf", b"abc")
    copy = make_file(tmp_path / "Documents" / "a.pdf", b"abc")
    partial = make_file(tmp_path / "Documents" / f"{PARTIAL_PREFIX}xyz", b"ab")
    repo, mid, _ = pending(db, src, copy, 3)
    report = recover_incomplete(db)
    assert "leftover copy" in repo.get(mid).error
    assert src.exists() and copy.exists() and partial.exists()
    assert report.leftover_partials == [partial]


def test_completed_move_found_at_planned_destination(db, tmp_path):
    dest = make_file(tmp_path / "Documents" / "a.pdf", b"abc")
    repo, mid, _ = pending(db, tmp_path / "a.pdf", dest, 3)
    recover_incomplete(db)
    row = repo.get(mid)
    assert row.status is MovementStatus.COMPLETED and row.destination_path == str(dest)


def test_completed_move_found_under_conflict_name(db, tmp_path):
    make_file(tmp_path / "Documents" / "a.pdf", b"DIFFERENT SIZE")
    renamed = make_file(tmp_path / "Documents" / "a (1).pdf", b"abc")
    repo, mid, _ = pending(db, tmp_path / "a.pdf", tmp_path / "Documents" / "a.pdf", 3)
    recover_incomplete(db)
    row = repo.get(mid)
    assert row.status is MovementStatus.COMPLETED and row.final_name == "a (1).pdf"
    assert renamed.exists()


def test_file_nowhere_is_failed_with_clear_message(db, tmp_path):
    repo, mid, _ = pending(db, tmp_path / "a.pdf", tmp_path / "Documents" / "a.pdf", 3)
    recover_incomplete(db)
    row = repo.get(mid)
    assert row.status is MovementStatus.FAILED and "Outcome unknown" in row.error


def test_ambiguous_candidates_are_not_guessed(db, tmp_path):
    make_file(tmp_path / "Documents" / "a.pdf", b"abc")
    make_file(tmp_path / "Documents" / "a (1).pdf", b"xyz")
    repo, mid, _ = pending(db, tmp_path / "a.pdf", tmp_path / "Documents" / "a (2).pdf", 3 )
    recover_incomplete(db)
    row = repo.get(mid)
    assert row.status is MovementStatus.FAILED and "several candidates" in row.error


def undo_pending(db, original, moved, size):
    repo, mid, op = pending(db, original, moved, size)
    repo.mark_completed(mid, moved)
    repo.begin_undo(mid)
    return repo, mid


def test_undo_interrupted_before_move_returns_to_completed(db, tmp_path):
    moved = make_file(tmp_path / "Documents" / "a.pdf", b"abc")
    repo, mid = undo_pending(db, tmp_path / "a.pdf", moved, 3)
    recover_incomplete(db)
    assert repo.get(mid).status is MovementStatus.COMPLETED and moved.exists()


def test_undo_interrupted_after_move_becomes_undone(db, tmp_path):
    restored = make_file(tmp_path / "a.pdf", b"abc")
    repo, mid = undo_pending(db, restored, tmp_path / "Documents" / "a.pdf", 3)
    recover_incomplete(db)
    row = repo.get(mid)
    assert row.status is MovementStatus.UNDONE and row.restored_path == str(restored)


def test_undo_interrupted_with_files_in_both_places_deletes_nothing(db, tmp_path):
    restored = make_file(tmp_path / "a.pdf", b"abc")
    moved = make_file(tmp_path / "Documents" / "a.pdf", b"abc")
    repo, mid = undo_pending(db, restored, moved, 3)
    recover_incomplete(db)
    row = repo.get(mid)
    assert row.status is MovementStatus.COMPLETED and "verify manually" in row.error
    assert restored.exists() and moved.exists()


def test_undo_interrupted_with_file_missing_everywhere_fails(db, tmp_path):
    repo, mid = undo_pending(db, tmp_path / "a.pdf", tmp_path / "Documents" / "a.pdf", 3)
    recover_incomplete(db)
    assert repo.get(mid).status is MovementStatus.FAILED


def test_recovery_is_idempotent_and_ignores_finished_work(db, tmp_path):
    src = make_file(tmp_path / "a.pdf", b"abc")
    pending(db, src, tmp_path / "Documents" / "a.pdf", 3)
    assert recover_incomplete(db).needed_recovery
    again = recover_incomplete(db)
    assert not again.needed_recovery and again.actions == []


def test_crash_between_move_and_journal_update_is_recovered_then_undoable(db, tmp_path, classifier):
    """Simulates a crash after the file moved but before the journal was updated."""
    root = tmp_path / "dl"
    make_file(root / "a.pdf", b"payload")
    history = HistoryManager(db)
    session = history.begin_session(OperationMode.AUTOMATIC)

    class CrashBeforeAfterMove(JournalObserver):
        def after_move(self, item, result):  # process "died" here
            pass

    obs = CrashBeforeAfterMove(history.movements, session.operation_id)
    execute_plan(build_plan(root, classifier), observer=obs)
    (row,) = history.session_movements(session.operation_id)
    assert row.status is MovementStatus.PENDING and not (root / "a.pdf").exists()

    report = recover_incomplete(db)  # "next startup"
    (row,) = history.session_movements(session.operation_id)
    assert row.status is MovementStatus.COMPLETED and report.interrupted_operations
    result = UndoManager(history.movements).undo_movement(row.id)
    assert result.status is UndoStatus.UNDONE
    assert (root / "a.pdf").read_bytes() == b"payload"
