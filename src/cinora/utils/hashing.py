"""SHA-256 hashing helpers."""
from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path

CHUNK_SIZE = 1024 * 1024


class HashCancelled(Exception):
    """Raised when hashing is interrupted by a cancellation request."""


def sha256_file(
    path: Path,
    *,
    chunk_size: int = CHUNK_SIZE,
    cancel: Callable[[], bool] | None = None,
) -> str:
    """Return the hex SHA-256 of ``path``, reading in chunks.

    Raises ``HashCancelled`` if ``cancel()`` returns True between chunks and
    ``OSError`` if the file cannot be read.
    """
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(chunk_size):
            if cancel is not None and cancel():
                raise HashCancelled(str(path))
            digest.update(chunk)
    return digest.hexdigest()
