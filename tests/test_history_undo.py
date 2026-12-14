import sqlite3

from cinora.core.file_operations import MoveResult, MoveStatus
from cinora.database.repositories import (
    MovementStatus, OperationMode, OperationStatus)
from cinora.services import organizer, undo_manager
from cinora.services.history_manager import HistoryManager
from cinora.services.organizer import build_plan, execute_plan
from cinora.services.undo_manager import ConflictResolution, UndoManager, UndoStatus
from conftest import make_file


def organise(db, root, classifier, mode=OperationMode.MANUAL, **kw):
    history = HistoryManager(db)
    session = history.begin_session(mode)
    report = execute_plan(build_plan(root, classifier), observer=session.observer, **kw)
    status = history.finish_session(session, report)
    return history, session.operation_id, report, status


def test_session_is_journaled_with_full_detail(db, tmp_path, classifier):
    root = tmp_path / "dl"
    make_file(root / "a.pdf", b"12345")
    make_file(root / "Documents" / "a.pdf", b"old")
    history, op, report, status = organise(db, root, classifier)
    assert status is OperationStatus.COMPLETED and report.completed == 1
    (m,) = history.session_movements(op)
    assert m.status is MovementStatus.COMPLETED
    assert m.original_path == str(root / "a.pdf")
    assert m.destination_path == str(root / "Documents" / "a (1).pdf")
    assert (m.original_name, m.final_name, m.file_size) == ("a.pdf", "a (1).pdf", 5)
    operation = history.operations.get(op)
    assert operation.completed_at and operation.mode is OperationMode.MANUAL


def test_pending_row_is_committed_before_the_file_moves(db, tmp_path, classifier):
    root = tmp_path / "dl"
    src = make_file(root / "a.pdf")
    history = HistoryManager(db)
    session = history.begin_session(OperationMode.AUTOMATIC)
    seen = {}

    class Spy:
        def before_move(self, item):
            session.observer.before_move(item)
            (row,) = history.session_movements(session.operation_id)
            seen["status"], seen["source_exists"] = row.status, src.exists()

        def after_move(self, item, result):
            session.observer.after_move(item, result)

    execute_plan(build_plan(root, classifier), observer=Spy())
    assert seen == {"status": MovementStatus.PENDING, "source_exists": True}


def test_failures_are_recorded_and_session_is_partial(db, tmp_path, classifier, monkeypatch):
    root = tmp_path / "dl"
    make_file(root / "a.pdf")
    make_file(root / "b.pdf")
    real = organizer.move_file

    def flaky(src, *a, **k):
        if src.name == "a.pdf":
            return MoveResult(MoveStatus.FAILED, src, None, 0, "locked by another program")
        return real(src, *a, **k)

    monkeypatch.setattr(organizer, "move_file", flaky)
    history, op, report, status = organise(db, root, classifier)
    assert status is OperationStatus.PARTIAL
    by_name = {m.original_name: m for m in history.session_movements(op)}
    assert by_name["a.pdf"].status is MovementStatus.FAILED
    assert by_name["a.pdf"].error == "locked by another program"
    assert by_name["b.pdf"].status is MovementStatus.COMPLETED


def test_cancelled_and_empty_sessions(db, tmp_path, classifier):
    root = tmp_path / "dl"
    root.mkdir()
    _, op, _, status = organise(db, root, classifier)
    assert status is OperationStatus.COMPLETED  # nothing to do is not a failure
    make_file(root / "a.pdf")
    _, op2, _, status2 = organise(db, root, classifier, cancel=lambda: True)
    assert status2 is OperationStatus.CANCELLED


def test_history_listing_newest_first_with_counts(db, tmp_path, classifier):
    root = tmp_path / "dl"
    make_file(root / "a.pdf")
    organise(db, root, classifier, OperationMode.MANUAL)
    make_file(root / "b.mp3")
    organise(db, root, classifier, OperationMode.AUTOMATIC)
    sessions = HistoryManager(db).list_sessions()
    assert [s.operation.mode for s in sessions] == [OperationMode.AUTOMATIC, OperationMode.MANUAL]
    assert sessions[0].counts == {"COMPLETED": 1}


def test_undo_single_movement_restores_file(db, tmp_path, classifier):
    root = tmp_path / "dl"
    make_file(root / "a.pdf", b"content")
    history, op, _, _ = organise(db, root, classifier)
    (m,) = history.session_movements(op)
    result = UndoManager(history.movements).undo_movement(m.id)
    assert result.status is UndoStatus.UNDONE
    assert (root / "a.pdf").read_bytes() == b"content"
    assert not (root / "Documents" / "a.pdf").exists()
    row = history.movements.get(m.id)
    assert row.status is MovementStatus.UNDONE and row.restored_path == str(root / "a.pdf")


def test_undo_twice_is_not_possible(db, tmp_path, classifier):
    root = tmp_path / "dl"
    make_file(root / "a.pdf")
    history, op, _, _ = organise(db, root, classifier)
    (m,) = history.session_movements(op)
    undo = UndoManager(history.movements)
    assert undo.undo_movement(m.id).status is UndoStatus.UNDONE
    assert undo.undo_movement(m.id).status is UndoStatus.NOT_UNDOABLE
    assert undo.undo_movement(12345).status is UndoStatus.NOT_UNDOABLE


def test_undo_session_restores_everything_and_keeps_folders(db, tmp_path, classifier):
    root = tmp_path / "dl"
    names = ["a.pdf", "b.png", "c.zip", "d.xyz"]
    for n in names:
        make_file(root / n, n.encode())
    history, op, _, _ = organise(db, root, classifier)
    report = UndoManager(history.movements).undo_session(op)
    assert report.count(UndoStatus.UNDONE) == 4
    for n in names:
        assert (root / n).read_bytes() == n.encode()
    assert (root / "Documents").is_dir()  # folders are never deleted


def test_undo_conflict_is_reported_and_nothing_changes(db, tmp_path, classifier):
    root = tmp_path / "dl"
    make_file(root / "a.pdf", b"moved")
    history, op, _, _ = organise(db, root, classifier)
    make_file(root / "a.pdf", b"NEWER FILE")  # user downloaded a new a.pdf meanwhile
    (m,) = history.session_movements(op)
    result = UndoManager(history.movements).undo_movement(m.id)
    assert result.status is UndoStatus.CONFLICT
    assert (root / "a.pdf").read_bytes() == b"NEWER FILE"
    assert (root / "Documents" / "a.pdf").read_bytes() == b"moved"
    assert history.movements.get(m.id).status is MovementStatus.COMPLETED


def test_undo_conflict_resolutions_never_overwrite(db, tmp_path, classifier):
    root = tmp_path / "dl"
    make_file(root / "a.pdf", b"moved")
    history, op, _, _ = organise(db, root, classifier)
    make_file(root / "a.pdf", b"NEWER FILE")
    (m,) = history.session_movements(op)
    undo = UndoManager(history.movements)
    assert undo.undo_movement(m.id, ConflictResolution.SKIP).status is UndoStatus.SKIPPED
    assert history.movements.get(m.id).status is MovementStatus.COMPLETED
    result = undo.undo_movement(m.id, ConflictResolution.RENAME)
    assert result.status is UndoStatus.UNDONE and result.restored_path == root / "a (1).pdf"
    assert (root / "a.pdf").read_bytes() == b"NEWER FILE"
    assert (root / "a (1).pdf").read_bytes() == b"moved"


def test_session_undo_asks_resolver_for_conflicts(db, tmp_path, classifier):
    root = tmp_path / "dl"
    make_file(root / "a.pdf", b"1")
    make_file(root / "b.pdf", b"2")
    history, op, _, _ = organise(db, root, classifier)
    make_file(root / "a.pdf", b"other")
    asked = []

    def resolver(movement):
        asked.append(movement.original_name)
        return ConflictResolution.RENAME

    report = UndoManager(history.movements).undo_session(op, resolver)
    assert asked == ["a.pdf"] and report.count(UndoStatus.UNDONE) == 2
    no_resolver_history, op2, *_ = organise(db, root, classifier)  # new session for a.pdf(other), a (1).pdf, b.pdf
    make_file(root / "a.pdf", b"conflict again")
    rep = UndoManager(history.movements).undo_session(op2)
    assert rep.count(UndoStatus.CONFLICT) >= 1  # reported, untouched


def test_undo_fails_safely_if_file_missing_or_changed(db, tmp_path, classifier):
    root = tmp_path / "dl"
    make_file(root / "a.pdf", b"abc")
    make_file(root / "b.pdf", b"abc")
    history, op, _, _ = organise(db, root, classifier)
    (root / "Documents" / "a.pdf").unlink()  # user deleted it
    (root / "Documents" / "b.pdf").write_bytes(b"edited and longer")  # user edited it
    undo = UndoManager(history.movements)
    results = {history.movements.get(m.id).original_name: undo.undo_movement(m.id)
               for m in history.session_movements(op)}
    assert results["a.pdf"].status is UndoStatus.FAILED
    assert results["b.pdf"].status is UndoStatus.FAILED and "changed" in results["b.pdf"].message
    assert (root / "Documents" / "b.pdf").read_bytes() == b"edited and longer"
    assert all(m.status is MovementStatus.COMPLETED for m in history.session_movements(op))


def test_undo_recreates_missing_original_folder(db, tmp_path, classifier):
    root = tmp_path / "dl"
    make_file(root / "a.pdf", b"x")
    history, op, _, _ = organise(db, root, classifier)
    moved = root / "Documents" / "a.pdf"
    target_dir = tmp_path / "relocated"
    # simulate original folder vanishing: point journal at a non-existent parent
    db.execute("UPDATE file_movements SET original_path=? WHERE operation_id=?",
               (str(target_dir / "deep" / "a.pdf"), op))
    (m,) = history.session_movements(op)
    assert UndoManager(history.movements).undo_movement(m.id).status is UndoStatus.UNDONE
    assert (target_dir / "deep" / "a.pdf").read_bytes() == b"x" and not moved.exists()


def test_failed_restore_returns_to_completed_with_error(db, tmp_path, classifier, monkeypatch):
    root = tmp_path / "dl"
    make_file(root / "a.pdf", b"x")
    history, op, _, _ = organise(db, root, classifier)
    (m,) = history.session_movements(op)
    monkeypatch.setattr(undo_manager, "move_file", lambda *a, **k: MoveResult(
        MoveStatus.FAILED, a[0], None, 1, "Access denied or the file is in use by another program."))
    result = UndoManager(history.movements).undo_movement(m.id)
    row = history.movements.get(m.id)
    assert result.status is UndoStatus.FAILED
    assert row.status is MovementStatus.COMPLETED and "in use" in row.error
    assert (root / "Documents" / "a.pdf").exists()
