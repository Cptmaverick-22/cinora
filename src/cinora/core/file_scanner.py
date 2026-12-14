"""Non-recursive directory scanner that yields only safely organisable files."""
from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from cinora.core.classifier import Classifier
from cinora.core.validator import (
    is_hidden_or_system,
    is_ignored_name,
    is_link_or_reparse,
    is_regular_file,
    is_temporary_download,
)


class ScanError(Exception):
    """The scan root itself cannot be scanned."""


@dataclass(frozen=True)
class ScannedFile:
    """A file eligible for organisation."""

    path: Path
    size: int
    modified: float
    category: str
    rule_name: str | None = None


@dataclass(frozen=True)
class SkippedEntry:
    """An entry deliberately not organised, with the reason."""

    path: Path
    reason: str


@dataclass
class ScanResult:
    root: Path
    files: list[ScannedFile] = field(default_factory=list)
    skipped: list[SkippedEntry] = field(default_factory=list)
    cancelled: bool = False


def scan_directory(
    root: Path | str,
    classifier: Classifier,
    *,
    cancel: Callable[[], bool] | None = None,
) -> ScanResult:
    """Scan the top level of ``root``.

    Sub-directories (including Cinora's category folders) are ignored and never
    entered. Symlinks, junctions/reparse points, hidden/system files, shell
    housekeeping files and incomplete downloads are skipped and reported.
    """
    root = Path(root)
    result = ScanResult(root=root)
    try:
        entries = list(os.scandir(root))
    except FileNotFoundError as exc:
        raise ScanError(f"Folder not found: {root}") from exc
    except NotADirectoryError as exc:
        raise ScanError(f"Not a folder: {root}") from exc
    except OSError as exc:
        raise ScanError(f"Cannot read folder {root}: {exc.strerror or exc}") from exc

    for entry in sorted(entries, key=lambda e: e.name.lower()):
        if cancel is not None and cancel():
            result.cancelled = True
            break
        path = Path(entry.path)
        try:
            st = entry.stat(follow_symlinks=False)
            if is_link_or_reparse(st):
                if not entry.is_dir(follow_symlinks=False) or entry.is_symlink():
                    result.skipped.append(SkippedEntry(path, "link or reparse point"))
                else:
                    result.skipped.append(SkippedEntry(path, "junction or reparse point"))
                continue
            if entry.is_dir(follow_symlinks=False):
                continue  # folders are never organised or entered
            if not is_regular_file(st):
                result.skipped.append(SkippedEntry(path, "not a regular file"))
            elif is_hidden_or_system(st) or is_ignored_name(entry.name):
                result.skipped.append(SkippedEntry(path, "hidden or system file"))
            elif is_temporary_download(entry.name):
                result.skipped.append(SkippedEntry(path, "incomplete download"))
            else:
                classification = classifier.classify(path)
                result.files.append(
                    ScannedFile(path, st.st_size, st.st_mtime,
                                classification.category, classification.rule_name)
                )
        except OSError as exc:
            result.skipped.append(SkippedEntry(path, f"unreadable: {exc.strerror or exc}"))
    return result
