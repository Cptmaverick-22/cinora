"""SQLite connections, transactions, integrity checks, backup and corruption recovery.

Connections run in autocommit mode (``isolation_level=None``): every single
statement is its own durable transaction, which is what the operation journal
needs. Use :func:`transaction` to group several statements atomically.
A connection must only be used from the thread that created it; workers open
their own connection.
"""
from __future__ import annotations

import logging
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)
BUSY_TIMEOUT_SECONDS = 5.0
BACKUP_PREFIX = "cinora-"


class DatabaseError(Exception):
    """A database problem that must not trigger automatic quarantine/repair."""


def utc_now() -> str:
    """Current UTC time as an ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: Path | str) -> sqlite3.Connection:
    """Open a connection with integrity-oriented settings."""
    conn = sqlite3.connect(str(path), timeout=BUSY_TIMEOUT_SECONDS, isolation_level=None)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        mode_row = conn.execute("PRAGMA journal_mode").fetchone()
        if mode_row is None or str(mode_row[0]).lower() != "wal":
            conn.execute("PRAGMA journal_mode=WAL").fetchone()
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("PRAGMA cache_size=-4000")
    except sqlite3.Error:
        conn.close()
        raise
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Atomic group of statements (not re-entrant)."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def integrity_ok(conn: sqlite3.Connection) -> bool:
    """True if ``PRAGMA integrity_check`` reports ok."""
    return conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def backup_database(conn: sqlite3.Connection, backups_dir: Path, keep: int = 5) -> Path:
    """Write a consistent backup copy and prune to the newest ``keep`` backups."""
    backups_dir.mkdir(parents=True, exist_ok=True)
    target = backups_dir / f"{BACKUP_PREFIX}{datetime.now(timezone.utc):%Y%m%dT%H%M%S%f}.db"
    dest = sqlite3.connect(str(target))
    try:
        conn.backup(dest)
    finally:
        dest.close()
    for old in sorted(backups_dir.glob(f"{BACKUP_PREFIX}*.db"))[:-keep]:
        try:
            old.unlink()
        except OSError:
            log.warning("Could not prune old backup %s", old, exc_info=True)
    return target


@dataclass
class OpenResult:
    """An open connection plus what (if anything) had to be repaired."""

    conn: sqlite3.Connection
    quarantined: Path | None = None  # damaged file moved aside, never deleted
    restored_from: Path | None = None  # backup that replaced it


def _open_verified(db_path: Path, backups_dir: Path) -> sqlite3.Connection:
    from cinora.database import schema  # local import: schema imports this module

    try:
        conn = connect(db_path)
    except sqlite3.OperationalError as exc:
        raise DatabaseError(f"Cannot open database: {exc}") from exc
    try:
        if not integrity_ok(conn):
            raise sqlite3.DatabaseError("integrity check failed")
        version = schema.current_version(conn)
        if 0 < version < schema.SCHEMA_VERSION:
            backup_database(conn, backups_dir)  # safety copy before migrating
        schema.migrate(conn)
        return conn
    except sqlite3.OperationalError as exc:
        conn.close()
        raise DatabaseError(f"Cannot use database: {exc}") from exc
    except BaseException:
        conn.close()
        raise


def _quarantine(db_path: Path) -> Path | None:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    moved: Path | None = None
    for suffix in ("", "-wal", "-shm"):
        src = db_path.with_name(db_path.name + suffix)
        if src.exists():
            target = db_path.with_name(f"{db_path.name}.corrupt-{stamp}{suffix}")
            src.rename(target)
            moved = moved or target
    return moved


def _restore_latest_backup(db_path: Path, backups_dir: Path) -> Path | None:
    for candidate in sorted(backups_dir.glob(f"{BACKUP_PREFIX}*.db"), reverse=True):
        try:
            probe = sqlite3.connect(str(candidate))
            try:
                ok = probe.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            finally:
                probe.close()
        except sqlite3.DatabaseError:
            continue
        if ok:
            shutil.copy2(candidate, db_path)
            return candidate
    return None


def open_database(db_path: Path | str, backups_dir: Path | str) -> OpenResult:
    """Open (creating/migrating as needed) the Cinora database.

    If the file is corrupt it is moved aside (never deleted) and the newest
    healthy backup is restored; with no usable backup a fresh database is
    created. A locked database or one from a newer Cinora raises
    ``DatabaseError`` and is left untouched.
    """
    db_path, backups_dir = Path(db_path), Path(backups_dir)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        return OpenResult(_open_verified(db_path, backups_dir))
    except sqlite3.DatabaseError as exc:
        log.error("Database damaged (%s); quarantining and recovering.", exc)
    quarantined = _quarantine(db_path)
    restored = _restore_latest_backup(db_path, backups_dir)
    try:
        return OpenResult(_open_verified(db_path, backups_dir), quarantined, restored)
    except sqlite3.DatabaseError:
        if restored is None:
            raise
        log.error("Backup %s was unusable; starting fresh.", restored)
        _quarantine(db_path)
        return OpenResult(_open_verified(db_path, backups_dir), quarantined, None)
