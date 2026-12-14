"""Identify-only duplicate file detection (group by size, then SHA-256)."""
from __future__ import annotations

import logging
import os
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


def _collect_regular_files(
    directory: Path,
    *,
    include_subdirs: bool,
    cancel: Callable[[], bool] | None,
) -> list[tuple[Path, int]]:
    try:
        entries = list(os.scandir(directory))
    except FileNotFoundError as exc:
        raise ScanError(f"Folder not found: {directory}") from exc
    except NotADirectoryError as exc:
        raise ScanError(f"Not a folder: {directory}") from exc
    except OSError as exc:
        raise ScanError(f"Cannot read folder {directory}: {exc.strerror or exc}") from exc

    collected: list[tuple[Path, int]] = []
    subdirs: list[Path] = []
    for entry in sorted(entries, key=lambda e: e.name.lower()):
        if cancel is not None and cancel():
            break
        path = Path(entry.path)
        try:
            st = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        if is_link_or_reparse(st):
            continue
        if entry.is_dir(follow_symlinks=False):
            if include_subdirs:
                subdirs.append(path)
            continue
        if (
            is_regular_file(st)
            and st.st_size > 0
            and not is_hidden_or_system(st)
            and not is_ignored_name(entry.name)
            and not is_temporary_download(entry.name)
        ):
            collected.append((path, st.st_size))

    for sub in subdirs:
        if cancel is not None and cancel():
            break
        try:
            sub_entries = list(os.scandir(sub))
        except OSError:
            continue
        for entry in sorted(sub_entries, key=lambda e: e.name.lower()):
            if cancel is not None and cancel():
                break
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if (
                is_regular_file(st)
                and st.st_size > 0
                and not is_hidden_or_system(st)
                and not is_ignored_name(entry.name)
                and not is_temporary_download(entry.name)
            ):
                collected.append((Path(entry.path), st.st_size))
    return collected


def find_duplicates(
    root: Path | str,
    *,
    include_subfolders: bool = True,
    cancel: Callable[[], bool] | None = None,
    progress: Callable[[int, int, str], None] | None = None,
) -> DuplicateReport:
    """Find duplicate files in ``root`` (and direct non-link subfolders) by size + SHA-256.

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
    total_to_hash = sum(len(paths) for _, paths in candidates)
    hashed = 0

    for size, paths in candidates:
        by_hash: dict[str, list[Path]] = defaultdict(list)
        for path in paths:
            if cancel is not None and cancel():
                report.cancelled = True
                return report
            hashed += 1
            if progress is not None:
                progress(hashed, total_to_hash, f"Hashing {path.name}")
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

    report.groups.sort(key=lambda g: g.wasted_bytes, reverse=True)
    return report
