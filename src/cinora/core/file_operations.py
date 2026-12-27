"""Safe file movement: no overwrites, verified results, verified cross-volume copy.

Guarantees (see docs/SAFETY.md):
* Existing files are never overwritten; conflicts get ``name (1).ext`` etc.
* Source files are never deleted unless an identical copy is verified first.
* A move is only reported COMPLETED after the destination is verified and the
  source is gone.
* Symlinks, junctions and other non-regular files are refused.
"""
from __future__ import annotations

import errno
import hashlib
import logging
import os
import shutil
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from cinora.core.validator import PARTIAL_PREFIX, is_regular_file
from cinora.utils.hashing import CHUNK_SIZE, sha256_file

log = logging.getLogger(__name__)

MAX_CONFLICT_ATTEMPTS = 10_000
_WIN_ERROR_NOT_SAME_DEVICE = 17


class MoveStatus(str, Enum):
    """Outcome of one move attempt."""

    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    DRY_RUN = "DRY_RUN"
    SKIPPED = "SKIPPED"


@dataclass(frozen=True)
class MoveResult:
    """What happened to one file. ``destination`` is the verified final path."""

    status: MoveStatus
    source: Path
    destination: Path | None
    size: int = 0
    error: str | None = None
    method: str | None = None  # "rename" or "copy"
    renamed: bool = False  # True if a conflict forced a different file name

    @property
    def succeeded(self) -> bool:
        return self.status is MoveStatus.COMPLETED


class _VerificationError(Exception):
    """Copy or move could not be verified."""


def split_name(filename: str) -> tuple[str, str]:
    """Split into (stem, suffix) treating '.tar.gz'-style names as one suffix."""
    path = Path(filename)
    suffix, stem = path.suffix, path.stem
    if suffix and stem.lower().endswith(".tar"):
        return stem[:-4], ".tar" + suffix
    return stem, suffix


def candidate_names(filename: str) -> Iterator[str]:
    """Yield ``filename`` then ``stem (1).ext``, ``stem (2).ext`` ..."""
    yield filename
    stem, suffix = split_name(filename)
    for n in range(1, MAX_CONFLICT_ATTEMPTS + 1):
        yield f"{stem} ({n}){suffix}"


def unique_destination(
    directory: Path,
    filename: str,
    exists: Callable[[Path], bool] = os.path.lexists,
) -> Path:
    """First non-existing path for ``filename`` in ``directory``.

    Uses ``lexists`` so dangling symlinks also count as occupied.
    """
    for name in candidate_names(filename):
        candidate = directory / name
        if not exists(candidate):
            return candidate
    raise OSError(f"No free file name for {filename!r} in {directory}")


def _rename_no_overwrite(src: Path, dst: Path) -> None:
    """Rename ``src`` to ``dst`` on one volume, failing if ``dst`` exists."""
    if os.name == "nt":
        os.rename(src, dst)  # Windows raises FileExistsError instead of replacing
        return
    os.link(src, dst)  # atomic, raises FileExistsError if dst exists
    try:
        os.unlink(src)
    except OSError:
        os.unlink(dst)  # roll back the extra link; source stays intact
        raise


def _is_cross_device(exc: OSError) -> bool:
    return exc.errno == errno.EXDEV or getattr(exc, "winerror", None) == _WIN_ERROR_NOT_SAME_DEVICE


def _friendly(exc: BaseException) -> str:
    if isinstance(exc, PermissionError):
        return "Access denied or the file is in use by another program."
    if isinstance(exc, FileNotFoundError):
        return "The file no longer exists."
    if isinstance(exc, OSError):
        return exc.strerror or str(exc)
    return str(exc)


def _fail(source: Path, size: int, message: str) -> MoveResult:
    log.warning("Move failed for %s: %s", source, message)
    return MoveResult(MoveStatus.FAILED, source, None, size, message)


def move_file(
    source: Path | str,
    destination_dir: Path | str,
    *,
    filename: str | None = None,
    dry_run: bool = False,
    verify_hash: bool = True,
) -> MoveResult:
    """Move ``source`` into ``destination_dir`` without ever overwriting.

    ``filename`` overrides the target name (default: the source name). With
    ``dry_run`` nothing is touched, not even directory creation.
    """
    source, destination_dir = Path(source), Path(destination_dir)
    name = filename or source.name
    try:
        st = source.lstat()
    except OSError as exc:
        return _fail(source, 0, _friendly(exc))
    if not is_regular_file(st):
        return _fail(source, 0, "Not a regular file (links and special files are never moved).")
    size = st.st_size

    if dry_run:
        try:
            planned = unique_destination(destination_dir, name)
        except OSError as exc:
            return _fail(source, size, _friendly(exc))
        return MoveResult(MoveStatus.DRY_RUN, source, planned, size, renamed=planned.name != name)

    try:
        if destination_dir.resolve() == source.resolve().parent:
            return MoveResult(MoveStatus.SKIPPED, source, source, size,
                              error="Already in the destination folder.")
        destination_dir.mkdir(parents=True, exist_ok=True)
        if destination_dir.is_symlink() or not destination_dir.is_dir():
            return _fail(source, size, "Destination is not a regular folder.")
    except OSError as exc:
        return _fail(source, size, f"Cannot prepare destination folder: {_friendly(exc)}")

    try:
        for candidate_name in candidate_names(name):
            candidate = destination_dir / candidate_name
            try:
                _rename_no_overwrite(source, candidate)
            except FileExistsError:
                continue
            except OSError as exc:
                if _is_cross_device(exc):
                    return _copy_verify_delete(source, destination_dir, name, size, verify_hash)
                return _fail(source, size, _friendly(exc))
            return _verify_rename(source, candidate, size, candidate_name != name)
        return _fail(source, size, "Could not find a free file name.")
    except OSError as exc:  # defensive: candidate generation failure etc.
        return _fail(source, size, _friendly(exc))


def _verify_rename(source: Path, dest: Path, size: int, renamed: bool) -> MoveResult:
    try:
        dest_ok = dest.is_file() and dest.stat().st_size == size
    except OSError:
        dest_ok = False
    if dest_ok and not os.path.lexists(source):
        return MoveResult(MoveStatus.COMPLETED, source, dest, size, method="rename", renamed=renamed)
    return _fail(source, size, "Move could not be verified; check both locations.")


def _copy_and_sha256(src: Path, dst: Path, chunk_size: int = CHUNK_SIZE) -> str:
    """Copy ``src`` to ``dst`` while computing the SHA-256 of bytes read."""
    digest = hashlib.sha256()
    with open(src, "rb") as reader, open(dst, "wb") as writer:
        while chunk := reader.read(chunk_size):
            digest.update(chunk)
            writer.write(chunk)
    shutil.copystat(src, dst)
    return digest.hexdigest()


def _copy_verify_delete(
    source: Path, destination_dir: Path, name: str, size: int, verify_hash: bool
) -> MoveResult:
    """Cross-volume move: copy -> verify -> place under final name -> delete source.

    The copy is written under a ``.cinora-partial-*`` name so an interruption
    never leaves something that looks like a finished file. When ``verify_hash``
    is enabled, the source digest is computed during copy and then compared
    against the written partial file (2 passes instead of 3).
    """
    partial = destination_dir / f"{PARTIAL_PREFIX}{uuid.uuid4().hex}"
    final: Path | None = None
    try:
        before = source.stat()
        if verify_hash:
            source_digest = _copy_and_sha256(source, partial)
        else:
            shutil.copy2(source, partial)
            source_digest = None
        if partial.stat().st_size != size:
            raise _VerificationError("Copied file size does not match the original.")
        after = source.stat()
        if (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
            raise _VerificationError("The file changed while it was being copied.")
        if verify_hash and sha256_file(partial) != source_digest:
            raise _VerificationError("Copied file checksum does not match the original.")
        for candidate_name in candidate_names(name):
            candidate = destination_dir / candidate_name
            try:
                _rename_no_overwrite(partial, candidate)
            except FileExistsError:
                continue
            final = candidate
            break
        if final is None:
            raise _VerificationError("Could not find a free file name.")
        try:
            os.unlink(source)
        except OSError:
            os.unlink(final)  # our own verified copy; roll back, keep the original
            final = None
            raise
        return MoveResult(MoveStatus.COMPLETED, source, final, size,
                          method="copy", renamed=final.name != name)
    except (OSError, _VerificationError) as exc:
        return _fail(source, size, _friendly(exc))
    finally:
        if os.path.lexists(partial):
            try:
                os.unlink(partial)
            except OSError:
                log.exception("Could not remove partial copy %s", partial)
