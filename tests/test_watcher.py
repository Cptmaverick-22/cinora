"""Tests for Phase 4 automatic folder watcher and stability checks."""
from __future__ import annotations

from cinora.database.connection import open_database
from cinora.database.repositories import OperationMode
from cinora.services.history_manager import HistoryManager
from cinora.services.watcher import FolderWatcher
from tests.conftest import make_file


def test_watcher_waits_for_stability_and_skips_temp_files(tmp_path, classifier):
    root = tmp_path / "downloads"
    root.mkdir()
    db_path = tmp_path / "appdata" / "cinora.db"
    opened = open_database(db_path, tmp_path / "appdata" / "backups")
    opened.conn.close()

    moved = []
    watcher = FolderWatcher(
        root,
        db_path,
        classifier,
        stability_checks=2,
        stability_interval=0.1,
        on_moved=moved.append,
    )

    temp_file = make_file(root / "video.mp4.crdownload", b"part1")
    watcher.notify_path(temp_file)
    assert watcher.poll_once() == []

    real_file = make_file(root / "invoice.pdf", b"v1")
    watcher.notify_path(real_file)
    # 1st tick: stable_ticks == 1 (< 2) -> not moved yet
    assert watcher.poll_once() == []
    assert real_file.exists()

    # Simulate file still changing: resets stability counter
    real_file.write_bytes(b"v1-plus-more")
    assert watcher.poll_once() == []

    # Now unchanged across 2 consecutive polls -> moved & journaled as AUTOMATIC
    assert watcher.poll_once() == []
    results = watcher.poll_once()
    assert len(results) == 1
    assert results[0].succeeded
    assert not real_file.exists()
    assert (root / "Documents" / "invoice.pdf").exists()
    assert len(moved) == 1

    check = open_database(db_path, tmp_path / "appdata" / "backups")
    try:
        sessions = HistoryManager(check.conn).list_sessions()
        assert len(sessions) == 1
        assert sessions[0].operation.mode is OperationMode.AUTOMATIC
    finally:
        check.conn.close()


def test_watcher_live_observer_pause_and_resume(tmp_path, classifier):
    root = tmp_path / "downloads"
    root.mkdir()
    db_path = tmp_path / "appdata" / "cinora.db"
    opened = open_database(db_path, tmp_path / "appdata" / "backups")
    opened.conn.close()

    watcher = FolderWatcher(root, db_path, classifier, stability_checks=1, stability_interval=0.1)
    watcher.start()
    try:
        assert watcher.status_label == "Active"
        watcher.pause()
        assert watcher.status_label == "Paused"
        watcher.resume()
        assert watcher.status_label == "Active"
    finally:
        watcher.stop()
    assert watcher.status_label == "Off"
