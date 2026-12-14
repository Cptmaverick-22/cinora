"""Background worker for scanning duplicate files."""
from __future__ import annotations

from pathlib import Path

from cinora.services.duplicates import DuplicateReport, find_duplicates
from cinora.workers.base import Worker


class DuplicateScanWorker(Worker):
    """Finds duplicate files in a folder without blocking the GUI thread."""

    def __init__(self, root: Path, *, include_subfolders: bool = True) -> None:
        super().__init__()
        self._root = root
        self._include_subfolders = include_subfolders

    def work(self) -> DuplicateReport:
        return find_duplicates(
            self._root,
            include_subfolders=self._include_subfolders,
            cancel=self.is_cancelled,
            progress=self.report_progress,
        )
