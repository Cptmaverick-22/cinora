"""Tests for background workers (thread-local DB connections and progress)."""
from __future__ import annotations

from cinora.database.connection import open_database
from cinora.database.repositories import MovementStatus, OperationStatus
from cinora.services.history_manager import HistoryManager
from cinora.services.undo_manager import ConflictResolution, UndoStatus
from cinora.workers.organize_worker import OrganizeWorker
from cinora.workers.scan_worker import ScanPlanWorker, StatsWorker
from cinora.workers.undo_worker import UndoMovementWorker, UndoSessionWorker
from tests.conftest import make_file


def test_stats_and_scan_plan_workers(tmp_path, classifier):
    root = tmp_path / "downloads"
    make_file(root / "report.pdf", b"pdf-bytes")
    make_file(root / "photo.png", b"png")

    stats = StatsWorker(root, classifier).work()
    assert stats.loose_files == 2

    plan = ScanPlanWorker(root, classifier).work()
    assert len(plan.executable) == 2


def test_organize_and_undo_workers_use_worker_db_connection(tmp_path, classifier):
    root = tmp_path / "downloads"
    src = make_file(root / "notes.txt", b"hello")
    db_path = tmp_path / "appdata" / "cinora.db"
    backups_dir = tmp_path / "appdata" / "backups"
    opened = open_database(db_path, backups_dir)
    opened.conn.close()

    plan = ScanPlanWorker(root, classifier).work()
    dry_outcome = OrganizeWorker(db_path, plan, dry_run=True).work()
    assert dry_outcome.dry_run is True
    assert src.exists()

    progress_events = []
    real_worker = OrganizeWorker(db_path, plan, dry_run=False, verify_hash=True)
    real_worker.progress.connect(lambda c, t, m: progress_events.append((c, t, m)))
    real_outcome = real_worker.work()

    assert real_outcome.operation_status is OperationStatus.COMPLETED
    assert real_outcome.report.completed == 1
    assert progress_events and progress_events[-1][0] == 1
    assert not src.exists()
    assert (root / "Documents" / "notes.txt").exists()

    check = open_database(db_path, backups_dir)
    try:
        hm = HistoryManager(check.conn)
        sessions = hm.list_sessions()
        assert len(sessions) == 1
        movements = hm.session_movements(sessions[0].operation.id)
        assert len(movements) == 1
        assert movements[0].status is MovementStatus.COMPLETED
        movement_id = movements[0].id
        op_id = sessions[0].operation.id
    finally:
        check.conn.close()

    undo_res = UndoMovementWorker(db_path, movement_id).work()
    assert undo_res.status is UndoStatus.UNDONE
    assert src.exists()

    # Re-organise and test UndoSessionWorker with conflict rename
    plan2 = ScanPlanWorker(root, classifier).work()
    OrganizeWorker(db_path, plan2, dry_run=False).work()
    make_file(src, b"newer-file")  # force conflict on original path
    check2 = open_database(db_path, backups_dir)
    try:
        op_id = HistoryManager(check2.conn).list_sessions()[0].operation.id
    finally:
        check2.conn.close()

    session_report = UndoSessionWorker(db_path, op_id, ConflictResolution.RENAME).work()
    assert session_report.count(UndoStatus.UNDONE) == 1
    assert (root / "notes (1).txt").exists()
