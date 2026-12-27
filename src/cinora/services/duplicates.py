"""Identify-only duplicate file detection (size -> partial hash -> full SHA-256)."""
from __future__ import annotations

import hashlib
import logging
import os
import stat
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from cinora.core.file_scanner import ScanError
from cinora.core.validator import (
    is_hidden_or_system,
    is_ignored_name,
    is_link_or_reparse,
    is_regular_file,
    is_temporary_download,
)
from cinora.utils.hashing import HashCancelled, sha256_file

log = logging.getLogger(__name__)

_PARTIAL_HASH_BYTES = 64 * 1024  # first 64 KB + last 64 KB pre-filter
_PROGRESS_MIN_INTERVAL = 0.05  # seconds between UI progress signals


@dataclass(frozen=True)
class DuplicateGroup:
    """Two or more files sharing identical size and SHA-256 checksum."""

    sha256: str
    size: int
    paths: tuple[Path, ...]

    @property
    def wasted_bytes(self) -> int:
        return self.size * max(len(self.paths) - 1, 0)


@dataclass
class DuplicateReport:
    """Result of scanning a folder for duplicate files."""

    root: Path
    groups: list[DuplicateGroup] = field(default_factory=list)
    files_scanned: int = 0
    cancelled: bool = False

    @property
    def total_wasted_bytes(self) -> int:
        return sum(g.wasted_bytes for g in self.groups)

    @property
    def duplicate_file_count(self) -> int:
        return sum(max(len(g.paths) - 1, 0) for g in self.groups)


def _is_eligible_entry(name: str, st: os.stat_result) -> bool:
    return (
        is_regular_file(st)
        and st.st_size > 0
        and not is_hidden_or_system(st)
        and not is_ignored_name(name)
        and not is_temporary_download(name)
    )


def _scan_dir(
    directory: Path,
    *,
    raise_on_error: bool,
    collect_subdirs: bool,
    cancel: Callable[[], bool] | None,
) -> tuple[list[tuple[Path, int]], list[Path]]:
    try:
        entries = list(os.scandir(directory))
    except FileNotFoundError as exc:
        if raise_on_error:
            raise ScanError(f"Folder not found: {directory}") from exc
        return [], []
    except NotADirectoryError as exc:
        if raise_on_error:
            raise ScanError(f"Not a folder: {directory}") from exc
        return [], []
    except OSError as exc:
        if raise_on_error:
            raise ScanError(f"Cannot read folder {directory}: {exc.strerror or exc}") from exc
        return [], []

    collected: list[tuple[Path, int]] = []
    subdirs: list[Path] = []
    for entry in sorted(entries, key=lambda e: e.name.lower()):
        if cancel is not None and cancel():
            break
        try:
            st = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        if is_link_or_reparse(st):
            continue
        if stat.S_ISDIR(st.st_mode):
            if collect_subdirs:
                subdirs.append(Path(entry.path))
            continue
        if _is_eligible_entry(entry.name, st):
            collected.append((Path(entry.path), st.st_size))
    return collected, subdirs


def _collect_regular_files(
    directory: Path,
    *,
    include_subdirs: bool,
    cancel: Callable[[], bool] | None,
) -> list[tuple[Path, int]]:
    collected, subdirs = _scan_dir(
        directory, raise_on_error=True, collect_subdirs=include_subdirs, cancel=cancel
    )
    for sub in subdirs:
        if cancel is not None and cancel():
            break
        sub_files, _ = _scan_dir(sub, raise_on_error=False, collect_subdirs=False, cancel=cancel)
        collected.extend(sub_files)
    return collected


def _partial_hash(path: Path, size: int) -> str:
    """Fast head+tail SHA-256 pre-filter for files larger than 2 * _PARTIAL_HASH_BYTES."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        digest.update(handle.read(_PARTIAL_HASH_BYTES))
        handle.seek(max(size - _PARTIAL_HASH_BYTES, _PARTIAL_HASH_BYTES))
        digest.update(handle.read(_PARTIAL_HASH_BYTES))
    return digest.hexdigest()


def find_duplicates(
    root: Path | str,
    *,
    include_subfolders: bool = True,
    cancel: Callable[[], bool] | None = None,
    progress: Callable[[int, int, str], None] | None = None,
) -> DuplicateReport:
    """Find duplicate files in ``root`` (and direct non-link subfolders).

    Pipeline: size grouping -> head/tail partial hash (>128 KB) -> full SHA-256.
    Identify-only: never modifies, moves, or deletes any files.
    """
    root = Path(root)
    files = _collect_regular_files(root, include_subdirs=include_subfolders, cancel=cancel)
    report = DuplicateReport(root=root, files_scanned=len(files))
    if cancel is not None and cancel():
        report.cancelled = True
        return report

    by_size: dict[int, list[Path]] = defaultdict(list)
    for path, size in files:
        by_size[size].append(path)

    candidates = [(size, paths) for size, paths in by_size.items() if len(paths) >= 2]
    total_candidates = sum(len(paths) for _, paths in candidates)
    checked = 0
    last_emit = 0.0

    def _emit_progress(message: str, *, force: bool = False) -> None:
        nonlocal last_emit
        if progress is None or total_candidates == 0:
            return
        now = time.monotonic()
        if force or checked == 1 or checked == total_candidates or (now - last_emit) >= _PROGRESS_MIN_INTERVAL:
            last_emit = now
            progress(checked, total_candidates, message)

    for size, paths in candidates:
        if cancel is not None and cancel():
            report.cancelled = True
            return report

        # Stage 2: partial head+tail pre-hash for large files avoids full reads on mismatches.
        if size > 2 * _PARTIAL_HASH_BYTES:
            by_partial: dict[str, list[Path]] = defaultdict(list)
            for path in paths:
                if cancel is not None and cancel():
                    report.cancelled = True
                    return report
                try:
                    by_partial[_partial_hash(path, size)].append(path)
                except OSError:
                    log.warning("Could not pre-hash %s while checking duplicates", path, exc_info=True)
                    checked += 1
                    _emit_progress(f"Checking {path.name}")
                    continue
            narrowed_buckets: list[list[Path]] = []
            for bucket in by_partial.values():
                if len(bucket) >= 2:
                    narrowed_buckets.append(bucket)
                else:
                    checked += len(bucket)
                    _emit_progress(f"Skipped unique {bucket[0].name}")
        else:
            narrowed_buckets = [paths]

        # Stage 3: full chunked SHA-256 verification for true duplicates.
        for bucket in narrowed_buckets:
            by_hash: dict[str, list[Path]] = defaultdict(list)
            for path in bucket:
                if cancel is not None and cancel():
                    report.cancelled = True
                    return report
                checked += 1
                _emit_progress(f"Hashing {path.name}")
                try:
                    digest = sha256_file(path, cancel=cancel)
                except HashCancelled:
                    report.cancelled = True
                    return report
                except OSError:
                    log.warning("Could not hash %s while checking duplicates", path, exc_info=True)
                    continue
                by_hash[digest].append(path)

            for digest, group_paths in by_hash.items():
                if len(group_paths) >= 2:
                    report.groups.append(
                        DuplicateGroup(
                            sha256=digest,
                            size=size,
                            paths=tuple(sorted(group_paths, key=lambda p: str(p).lower())),
                        )
                    )

    if total_candidates > 0:
        _emit_progress("Finalising results", force=True)
    report.groups.sort(key=lambda g: g.wasted_bytes, reverse=True)
    return report
