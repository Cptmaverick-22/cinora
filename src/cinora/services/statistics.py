"""Folder statistics for the dashboard (real numbers only)."""
from __future__ import annotations

import logging
import os
import stat
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from cinora.core.classifier import Classifier
from cinora.core.file_scanner import scan_directory
from cinora.core.validator import PARTIAL_PREFIX, is_link_or_reparse, is_regular_file

log = logging.getLogger(__name__)


@dataclass
class CategoryStat:
    count: int = 0
    size: int = 0


@dataclass
class FolderStats:
    """Counts for files already in category folders plus loose files waiting."""

    root: Path
    categories: dict[str, CategoryStat] = field(default_factory=dict)
    loose_files: int = 0
    loose_bytes: int = 0
    organised_files: int = 0
    organised_bytes: int = 0

    @property
    def total_files(self) -> int:
        return self.loose_files + self.organised_files

    @property
    def total_bytes(self) -> int:
        return self.loose_bytes + self.organised_bytes


def compute_stats(root: Path | str, classifier: Classifier, *,
                  cancel: Callable[[], bool] | None = None) -> FolderStats:
    """Count files in ``root`` (loose) and in its category folders (organised).

    Raises ``ScanError`` if ``root`` cannot be read. Links are never followed.
    """
    root = Path(root)
    scan = scan_directory(root, classifier, cancel=cancel)
    stats = FolderStats(root=root, categories={n: CategoryStat() for n in classifier.registry.names})
    for f in scan.files:
        stats.loose_files += 1
        stats.loose_bytes += f.size
        cat = stats.categories.setdefault(f.category, CategoryStat())
        cat.count += 1
        cat.size += f.size
    for name in classifier.registry.names:
        if cancel is not None and cancel():
            break
        folder = root / name
        try:
            folder_st = folder.lstat()
        except OSError:
            continue
        if not stat.S_ISDIR(folder_st.st_mode) or is_link_or_reparse(folder_st):
            continue
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if entry.name.startswith(PARTIAL_PREFIX):
                        continue
                    try:
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if is_regular_file(st):
                        stats.organised_files += 1
                        stats.organised_bytes += st.st_size
                        cat = stats.categories[name]
                        cat.count += 1
                        cat.size += st.st_size
        except OSError:
            log.warning("Could not read category folder %s", folder, exc_info=True)
    return stats