"""Background workers for scanning, statistics and building organisation plans."""
from __future__ import annotations

from pathlib import Path

from cinora.core.classifier import Classifier
from cinora.services.organizer import OrganizePlan, build_plan
from cinora.services.statistics import FolderStats, compute_stats
from cinora.workers.base import Worker


class StatsWorker(Worker):
    """Computes dashboard statistics for a folder."""

    def __init__(self, root: Path, classifier: Classifier) -> None:
        super().__init__()
        self._root, self._classifier = root, classifier

    def work(self) -> FolderStats:
        return compute_stats(self._root, self._classifier, cancel=self.is_cancelled)


class ScanPlanWorker(Worker):
    """Scans a folder and builds an organisation preview plan."""

    def __init__(self, root: Path, classifier: Classifier) -> None:
        super().__init__()
        self._root, self._classifier = root, classifier

    def work(self) -> OrganizePlan:
        return build_plan(self._root, self._classifier, cancel=self.is_cancelled)
