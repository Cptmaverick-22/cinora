"""Schema definition and versioned migrations (tracked via PRAGMA user_version)."""
from __future__ import annotations

import sqlite3

from cinora.database.connection import DatabaseError, transaction

SCHEMA_VERSION = 1

MIGRATIONS: dict[int, list[str]] = {
    1: [
        """CREATE TABLE operations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at TEXT NOT NULL,
            completed_at TEXT,
            mode TEXT NOT NULL CHECK (mode IN ('MANUAL','AUTOMATIC')),
            status TEXT NOT NULL CHECK (status IN
                ('RUNNING','COMPLETED','PARTIAL','FAILED','CANCELLED','INTERRUPTED'))
        )""",
        """CREATE TABLE file_movements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            operation_id INTEGER NOT NULL REFERENCES operations(id) ON DELETE RESTRICT,
            original_path TEXT NOT NULL,
            destination_path TEXT NOT NULL,
            original_name TEXT NOT NULL,
            final_name TEXT NOT NULL,
            file_size INTEGER NOT NULL,
            status TEXT NOT NULL CHECK (status IN
                ('PENDING','COMPLETED','FAILED','UNDO_PENDING','UNDONE')),
            error TEXT,
            restored_path TEXT,
            timestamp TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_movements_operation ON file_movements(operation_id)",
        "CREATE INDEX idx_movements_status ON file_movements(status)",
        """CREATE TABLE settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )""",
    ],
}


def current_version(conn: sqlite3.Connection) -> int:
    """Schema version stored in the database (0 = empty)."""
    return conn.execute("PRAGMA user_version").fetchone()[0]


def migrate(conn: sqlite3.Connection) -> None:
    """Bring the database up to ``SCHEMA_VERSION``; each step is atomic."""
    version = current_version(conn)
    if version > SCHEMA_VERSION:
        raise DatabaseError(
            f"Database schema v{version} is newer than this Cinora (v{SCHEMA_VERSION}). "
            "Please update Cinora."
        )
    for target in range(version + 1, SCHEMA_VERSION + 1):
        with transaction(conn):
            for statement in MIGRATIONS[target]:
                conn.execute(statement)
            conn.execute(f"PRAGMA user_version={target}")
