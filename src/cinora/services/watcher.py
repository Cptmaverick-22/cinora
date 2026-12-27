"""Automatic folder monitoring using watchdog with download-stability checks."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from cinora.config import DEFAULT_STABILITY_CHECKS, DEFAULT_STABILITY_INTERVAL_SECONDS
from cinora.core.classifier import Classifier
from cinora.core.file_operations import MoveResult, MoveStatus, move_file
from cinora.core.validator import (
    is_hidden_or_system,
    is_ignored_name,
    is_link_or_reparse,
    is_regular_file,
    is_temporary_download,
)
from cinora.database.connection import connect
from cinora.database.repositories import OperationMode
from cinora.services.history_manager import HistoryManager
from cinora.services.organizer import ExecutionReport, PlannedMove, PlanStatus

log = logging.getLogger(__name__)


@dataclass
class _Candidate:
    size: int
    mtime_ns: int
    stable_ticks: int = 0


class _TopLevelEventHandler(FileSystemEventHandler):
    """Forwards top-level file arrivals and renames to FolderWatcher."""

    def __init__(self, watcher: "FolderWatcher") -> None:
        super().__init__()
        self._watcher = watcher

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._watcher.notify_path(Path(event.src_path))

    def on_modified(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._watcher.notify_path(Path(event.src_path))

    def on_moved(self, event: FileSystemEvent) -> None:
        if not event.is_directory and getattr(event, "dest_path", None):
            self._watcher.notify_path(Path(event.dest_path))


class FolderWatcher:
    """Watches ``root`` non-recursively and organises new files once stable."""

    def __init__(
        self,
        root: Path,
        db_path: Path,
        classifier: Classifier,
        *,
        verify_hash: bool = True,
        stability_checks: int = DEFAULT_STABILITY_CHECKS,
        stability_interval: float = DEFAULT_STABILITY_INTERVAL_SECONDS,
        on_moved: Callable[[MoveResult], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        self._root = Path(root)
        self._root_resolved = self._safe_resolve(self._root)
        self._db_path = Path(db_path)
        self._classifier = classifier
        self._verify_hash = verify_hash
        self._stability_checks = max(1, stability_checks)
        self._stability_interval = max(0.1, stability_interval)
        self._on_moved = on_moved
        self._on_error = on_error

        self._lock = threading.Lock()
        self._candidates: dict[Path, _Candidate] = {}
        self._observer: Observer | None = None
        self._poll_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._paused_event = threading.Event()
        self._running_event = threading.Event()

    @staticmethod
    def _safe_resolve(path: Path) -> Path:
        try:
            return path.resolve()
        except OSError:
            return path

    @property
    def is_running(self) -> bool:
        return self._running_event.is_set()

    @property
    def is_paused(self) -> bool:
        return self._paused_event.is_set()

    @property
    def status_label(self) -> str:
        if not self.is_running:
            return "Off"
        return "Paused" if self.is_paused else "Active"

    def update_settings(
        self,
        *,
        root: Path | None = None,
        classifier: Classifier | None = None,
        verify_hash: bool | None = None,
        stability_checks: int | None = None,
    ) -> None:
        was_running = self.is_running
        root_changed = root is not None and Path(root) != self._root
        if root_changed and was_running:
            self.stop()
        with self._lock:
            if root is not None:
                self._root = Path(root)
                self._root_resolved = self._safe_resolve(self._root)
                self._candidates.clear()
            if classifier is not None:
                self._classifier = classifier
            if verify_hash is not None:
                self._verify_hash = verify_hash
            if stability_checks is not None:
                self._stability_checks = max(1, stability_checks)
        if root_changed and was_running:
            self.start()

    def start(self) -> None:
        if self.is_running:
            return
        if not self._root.is_dir():
            raise OSError(f"Cannot watch folder that does not exist: {self._root}")
        self._stop_event.clear()
        self._paused_event.clear()
        observer = Observer()
        observer.schedule(_TopLevelEventHandler(self), str(self._root), recursive=False)
        observer.start()
        self._observer = observer
        self._running_event.set()
        thread = threading.Thread(
            target=self._poll_loop,
            name="cinora-folder-watcher",
            daemon=True,
        )
        self._poll_thread = thread
        thread.start()

    def stop(self) -> None:
        if not self.is_running:
            return
        self._running_event.clear()
        self._stop_event.set()
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=3.0)
            self._observer = None
        if self._poll_thread is not None:
            self._poll_thread.join(timeout=3.0)
            self._poll_thread = None
        with self._lock:
            self._candidates.clear()

    def pause(self) -> None:
        self._paused_event.set()

    def resume(self) -> None:
        self._paused_event.clear()

    def notify_path(self, path: Path) -> None:
        """Register or reset stability tracking for a newly touched top-level path."""
        try:
            parent_resolved = path.parent.resolve()
        except OSError:
            return
        with self._lock:
            root_resolved = self._root_resolved
        if parent_resolved != root_resolved:
            return
        if is_temporary_download(path.name) or is_ignored_name(path.name):
            return
        try:
            st = path.lstat()
        except OSError:
            return
        if not is_regular_file(st) or is_hidden_or_system(st):
            return
        with self._lock:
            existing = self._candidates.get(path)
            if existing is not None and (existing.size, existing.mtime_ns) == (st.st_size, st.st_mtime_ns):
                return
            self._candidates[path] = _Candidate(st.st_size, st.st_mtime_ns, stable_ticks=0)

    def _poll_loop(self) -> None:
        while not self._stop_event.wait(self._stability_interval):
            if self.is_paused:
                continue
            try:
                self.poll_once()
            except Exception as exc:  # noqa: BLE001 - watcher must never silently die
                log.exception("Automatic monitoring cycle failed")
                if self._on_error is not None:
                    try:
                        self._on_error(str(exc))
                    except Exception:  # noqa: BLE001
                        log.debug("Monitor error callback failed during shutdown")

    def poll_once(self) -> list[MoveResult]:
        """Evaluate tracked candidates once and move any that are stable."""
        ready: list[tuple[Path, int]] = []
        with self._lock:
            root = self._root
            root_resolved = self._root_resolved
            classifier = self._classifier
            verify_hash = self._verify_hash
            checks_needed = self._stability_checks
            for path in list(self._candidates):
                try:
                    if path.parent.resolve() != root_resolved:
                        del self._candidates[path]
                        continue
                    st = path.lstat()
                except OSError:
                    del self._candidates[path]
                    continue

                if (
                    not is_regular_file(st)
                    or is_hidden_or_system(st)
                    or is_ignored_name(path.name)
                    or is_temporary_download(path.name)
                ):
                    del self._candidates[path]
                    continue

                cand = self._candidates[path]
                if (st.st_size, st.st_mtime_ns) != (cand.size, cand.mtime_ns):
                    cand.size = st.st_size
                    cand.mtime_ns = st.st_mtime_ns
                    cand.stable_ticks = 0
                    continue

                cand.stable_ticks += 1
                if cand.stable_ticks >= checks_needed:
                    del self._candidates[path]
                    ready.append((path, st.st_size))

        if not ready:
            return []

        results: list[MoveResult] = []
        conn = connect(self._db_path)
        try:
            history = HistoryManager(conn)
            session = history.begin_session(OperationMode.AUTOMATIC)
            report = ExecutionReport()
            for path, size in ready:
                classification = classifier.classify(path)
                dest_dir = root / classification.category
                try:
                    if dest_dir.is_symlink() or (
                        dest_dir.exists()
                        and (not dest_dir.is_dir() or is_link_or_reparse(dest_dir.lstat()))
                    ):
                        res = MoveResult(
                            MoveStatus.FAILED,
                            path,
                            None,
                            size,
                            "Category folder path is unusable.",
                        )
                        report.results.append(res)
                        results.append(res)
                        continue
                except OSError:
                    continue

                item = PlannedMove(
                    source=path,
                    size=size,
                    category=classification.category,
                    destination_dir=dest_dir,
                    destination=dest_dir / path.name,
                    status=PlanStatus.READY,
                    rule_name=classification.rule_name,
                )
                try:
                    session.observer.before_move(item)
                except Exception as exc:  # noqa: BLE001
                    log.exception("Journal error before automatic move of %s", path)
                    res = MoveResult(
                        MoveStatus.FAILED,
                        path,
                        None,
                        size,
                        f"Could not record operation: {exc}",
                    )
                    report.results.append(res)
                    results.append(res)
                    continue

                res = move_file(path, dest_dir, verify_hash=verify_hash)
                try:
                    session.observer.after_move(item, res)
                except Exception:  # noqa: BLE001
                    log.exception("Journal error after automatic move of %s", path)

                report.results.append(res)
                results.append(res)
                if self._on_moved is not None:
                    self._on_moved(res)

            history.finish_session(session, report)
        finally:
            conn.close()
        return results
