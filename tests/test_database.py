import os
import sqlite3

import pytest

from cinora.database import schema
from cinora.database.connection import (
    DatabaseError, backup_database, connect, integrity_ok, open_database, transaction)
from cinora.database.repositories import (
    InvalidTransition, MovementRepository, MovementStatus, OperationMode,
    OperationRepository, SettingsRepository)
from cinora.utils.paths import AppPaths


def test_schema_created_with_version_and_tables(db):
    assert schema.current_version(db) == schema.SCHEMA_VERSION
    names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"operations", "file_movements", "settings"} <= names
    assert integrity_ok(db)


def test_migrate_is_idempotent(db):
    schema.migrate(db)
    schema.migrate(db)
    assert schema.current_version(db) == schema.SCHEMA_VERSION


def test_pragmas_enabled(db):
    assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert db.execute("PRAGMA synchronous").fetchone()[0] == 2  # FULL


def test_foreign_key_enforced(db):
    with pytest.raises(sqlite3.IntegrityError):
        MovementRepository(db).add_pending(999, "a", "b", 1)


def test_newer_schema_refused_and_left_untouched(tmp_path):
    path = tmp_path / "x" / "cinora.db"
    first = open_database(path, tmp_path / "b")
    first.conn.execute("PRAGMA user_version=999")
    first.conn.close()
    with pytest.raises(DatabaseError):
        open_database(path, tmp_path / "b")
    assert path.exists() and not list(path.parent.glob("*.corrupt-*"))


def test_settings_roundtrip_and_upsert(db):
    s = SettingsRepository(db)
    assert s.get("theme") is None and s.get("theme", "light") == "light"
    s.set("theme", "dark")
    s.set("theme", "light")
    assert s.get("theme") == "light" and s.all() == {"theme": "light"}


def test_parameterised_queries_handle_hostile_and_unicode_paths(db):
    op = OperationRepository(db).create(OperationMode.MANUAL)
    repo = MovementRepository(db)
    evil = os.path.join("dl", "x'); DROP TABLE operations; --日本語 é.pdf")
    mid = repo.add_pending(op, evil, os.path.join("dl", "Documents", "ü.pdf"), 7)
    got = repo.get(mid)
    assert got.original_path == evil and got.final_name == "ü.pdf"
    assert OperationRepository(db).get(op) is not None


def test_transaction_commits_and_rolls_back(db):
    s = SettingsRepository(db)
    with transaction(db):
        s.set("a", "1")
    with pytest.raises(RuntimeError):
        with transaction(db):
            s.set("b", "2")
            raise RuntimeError("boom")
    assert s.get("a") == "1" and s.get("b") is None


def test_state_machine_rejects_illegal_and_stale_transitions(db):
    op = OperationRepository(db).create(OperationMode.AUTOMATIC)
    repo = MovementRepository(db)
    mid = repo.add_pending(op, "a", "b", 1)
    with pytest.raises(ValueError):
        repo.transition(mid, MovementStatus.PENDING, MovementStatus.UNDONE)
    repo.mark_completed(mid, "b")
    with pytest.raises(InvalidTransition):  # second writer loses
        repo.mark_completed(mid, "b")
    fid = repo.add_pending(op, "c", "d", 1)
    repo.mark_failed(fid, "x")
    with pytest.raises(ValueError):  # FAILED is terminal
        repo.transition(fid, MovementStatus.FAILED, MovementStatus.COMPLETED)


def test_backup_is_valid_and_pruned(db, tmp_path):
    SettingsRepository(db).set("k", "v")
    backups = tmp_path / "bk"
    paths = [backup_database(db, backups, keep=3) for _ in range(6)]
    assert len(list(backups.glob("cinora-*.db"))) == 3
    probe = sqlite3.connect(str(paths[-1]))
    try:
        assert probe.execute("SELECT value FROM settings WHERE key='k'").fetchone()[0] == "v"
    finally:
        probe.close()


def _corrupt(path):
    for suffix in ("-wal", "-shm"):
        side = path.with_name(path.name + suffix)
        if side.exists():
            side.unlink()
    path.write_bytes(b"this is definitely not a sqlite database" * 50)


def test_corrupt_database_quarantined_and_backup_restored(tmp_path):
    path, backups = tmp_path / "d" / "cinora.db", tmp_path / "bk"
    first = open_database(path, backups)
    SettingsRepository(first.conn).set("k", "from-backup")
    backup_database(first.conn, backups)
    first.conn.close()
    _corrupt(path)
    second = open_database(path, backups)
    try:
        assert second.quarantined is not None and second.quarantined.exists()
        assert second.restored_from is not None
        assert SettingsRepository(second.conn).get("k") == "from-backup"
    finally:
        second.conn.close()


def test_corrupt_database_without_backup_starts_fresh_but_keeps_evidence(tmp_path):
    path = tmp_path / "d" / "cinora.db"
    path.parent.mkdir()
    _corrupt(path)
    result = open_database(path, tmp_path / "bk")
    try:
        assert result.restored_from is None and result.quarantined.exists()
        assert integrity_ok(result.conn)
    finally:
        result.conn.close()


def test_app_paths_layout(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "environ", {"LOCALAPPDATA": str(tmp_path)})
    paths = AppPaths.default()
    assert paths.base == tmp_path / "Cinora"
    paths.ensure()
    for p in (paths.database_dir, paths.logs_dir, paths.backups_dir, paths.config_dir):
        assert p.is_dir()
    assert paths.db_file.name == "cinora.db"
    assert paths.categories_file.name == "categories.json"
    assert paths.rules_file.name == "rules.json"
