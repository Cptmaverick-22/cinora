"""Builds organisation plans (preview / dry-run) and executes approved plans."""
from __future__ import annotations

import logging
import os
import stat
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Protocol

from cinora.core.classifier import Classifier
from cinora.core.file_operations import MoveResult, MoveStatus, move_file, unique_destination
from cinora.core.file_scanner import ScanResult, SkippedEntry, scan_directory
from cinora.core.validator import is_link_or_reparse

log = logging.getLogger(__name__)


class PlanStatus(str, Enum):
    """Preview status of a planned move."""

    READY = "READY"
    RENAME = "RENAME"  # destination name taken; will be saved as 'name (n).ext'
    BLOCKED = "BLOCKED"  # category folder path unusable


@dataclass
class PlannedMove:
    """One proposed movement, shown in the preview."""

    source: Path
    size: int
    category: str
    destination_dir: Path
    destination: Path
    status: PlanStatus
    note: str = ""
    rule_name: str | None = None
    included: bool = True

    @property
    def requested_name(self) -> str:
        return self.source.name


@dataclass
class OrganizePlan:
    root: Path
    items: list[PlannedMove] = field(default_factory=list)
    skipped: list[SkippedEntry] = field(default_factory=list)

    @property
    def executable(self) -> list[PlannedMove]:
        """Items the user kept and that are not blocked."""
        return [i for i in self.items if i.included and i.status is not PlanStatus.BLOCKED]

    def set_included(self, source: Path, included: bool) -> None:
        for item in self.items:
            if item.source == source:
                item.included = included
                return
        raise KeyError(source)

    def category_counts(self) -> Counter[str]:
        return Counter(i.category for i in self.items if i.included)


class MovementObserver(Protocol):
    """Hook used by the journal (Phase 2). ``before_move`` runs before any move."""

    def before_move(self, item: PlannedMove) -> None: ...
    def after_move(self, item: PlannedMove, result: MoveResult) -> None: ...


@dataclass
class ExecutionReport:
    results: list[MoveResult] = field(default_factory=list)
    cancelled: bool = False

    def count(self, status: MoveStatus) -> int:
        return sum(1 for r in self.results if r.status is status)

    @property
    def completed(self) -> int:
        return self.count(MoveStatus.COMPLETED)

    @property
    def failed(self) -> int:
        return self.count(MoveStatus.FAILED)


def build_plan(
    root: Path | str,
    classifier: Classifier,
    *,
    scan: ScanResult | None = None,
    cancel: Callable[[], bool] | None = None,
) -> OrganizePlan:
    """Scan ``root`` (unless ``scan`` is given) and propose destinations.

    Nothing on disk is modified. Names are reserved inside the plan so two
    sources can never be previewed with the same destination.
    """
    root = Path(root)
    if scan is None:
        scan = scan_directory(root, classifier, cancel=cancel)
    plan = OrganizePlan(root=root, skipped=list(scan.skipped))
    folder_status_cache: dict[Path, tuple[PlanStatus, str]] = {}
    dir_names_cache: dict[Path, set[str]] = {}

    def _folder_status(folder: Path) -> tuple[PlanStatus, str]:
        cached = folder_status_cache.get(folder)
        if cached is not None:
            return cached
        try:
            st = folder.lstat()
        except FileNotFoundError:
            result = (PlanStatus.READY, "")
        except OSError as exc:
            result = (
                PlanStatus.BLOCKED,
                f"Cannot inspect category folder: {exc.strerror or exc}",
            )
        else:
            if not stat.S_ISDIR(st.st_mode) or is_link_or_reparse(st):
                result = (
                    PlanStatus.BLOCKED,
                    "Category folder path is unusable (a file or link is in the way).",
                )
            else:
                result = (PlanStatus.READY, "")
        folder_status_cache[folder] = result
        return result

    def _folder_names(folder: Path) -> set[str]:
        cached = dir_names_cache.get(folder)
        if cached is not None:
            return cached
        names: set[str] = set()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    names.add(os.path.normcase(entry.name))
        except OSError:
            pass
        dir_names_cache[folder] = names
        return names

    for f in scan.files:
        folder = root / f.category
        status, note = _folder_status(folder)
        dest = folder / f.path.name
        if status is not PlanStatus.BLOCKED:
            existing = _folder_names(folder)
            dest = unique_destination(
                folder,
                f.path.name,
                exists=lambda p, _ex=existing: os.path.normcase(p.name) in _ex,
            )
            existing.add(os.path.normcase(dest.name))
            if dest.name != f.path.name:
                status, note = PlanStatus.RENAME, f"Name taken; will be saved as '{dest.name}'."
        plan.items.append(PlannedMove(f.path, f.size, f.category, folder, dest, status, note, f.rule_name))
    return plan


def execute_plan(
    plan: OrganizePlan,
    *,
    dry_run: bool = False,
    verify_hash: bool = True,
    observer: MovementObserver | None = None,
    cancel: Callable[[], bool] | None = None,
    progress: Callable[[int, int, MoveResult], None] | None = None,
) -> ExecutionReport:
    """Execute the included items. Conflicts are re-resolved at move time.

    If ``observer.before_move`` raises, that file is NOT moved (no un-journaled
    moves). Cancellation stops before the next file; completed moves remain.
    """
    report = ExecutionReport()
    items = plan.executable
    for index, item in enumerate(items, start=1):
        if cancel is not None and cancel():
            report.cancelled = True
            break
        if dry_run:
            result = move_file(item.source, item.destination_dir,
                               filename=item.requested_name, dry_run=True)
        else:
            try:
                if observer is not None:
                    observer.before_move(item)
            except Exception as exc:  # noqa: BLE001 - must not move without a journal entry
                log.exception("Journal error before move of %s", item.source)
                result = MoveResult(MoveStatus.FAILED, item.source, None, item.size,
                                    f"Could not record operation; file not moved: {exc}")
                report.results.append(result)
                if progress:
                    progress(index, len(items), result)
                continue
            result = move_file(item.source, item.destination_dir,
                               filename=item.requested_name, verify_hash=verify_hash)
            if observer is not None:
                try:
                    observer.after_move(item, result)
                except Exception:  # noqa: BLE001 - move already happened; keep going
                    log.exception("Journal error after move of %s", item.source)
        report.results.append(result)
        if progress:
            progress(index, len(items), result)
    return report
