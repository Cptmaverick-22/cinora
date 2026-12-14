"""Shared helpers. All tests use temporary directories only."""
from pathlib import Path

import pytest

from cinora.core.categories import CategoryRegistry
from cinora.core.classifier import Classifier


@pytest.fixture
def classifier() -> Classifier:
    return Classifier(CategoryRegistry())


def make_file(path: Path, content: bytes = b"data") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


@pytest.fixture
def db(tmp_path):
    """A fresh migrated database in tmp_path/appdata (closed afterwards)."""
    from cinora.database.connection import open_database

    result = open_database(tmp_path / "appdata" / "cinora.db", tmp_path / "appdata" / "backups")
    yield result.conn
    result.conn.close()
