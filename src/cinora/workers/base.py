"""Background-task plumbing so the GUI never freezes."""
from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QObject, QThread, Signal, Slot

from cinora.core.file_scanner import ScanError

log = logging.getLogger(__name__)


def friendly_message(exc: Exception) -> str:
    """A short message for users; full details go to the log."""
    if isinstance(exc, ScanError):
        return str(exc)
    if isinstance(exc, PermissionError):
        return "Access was denied. The folder or file may be protected or in use."
    return "Something went wrong. Details were saved to the Cinora log file."


class Worker(QObject):
    """Base class: override ``work``; it runs on a background thread."""

    succeeded = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int, str)

    def __init__(self) -> None:
        super().__init__()
        self._cancel = threading.Event()

    def cancel(self) -> None:
        """Ask the worker to stop as soon as it safely can."""
        self._cancel.set()

    def is_cancelled(self) -> bool:
        return self._cancel.is_set()

    def report_progress(self, current: int, total: int, message: str = "") -> None:
        """Emit progress safely from the worker thread."""
        self.progress.emit(current, total, message)

    def work(self) -> object:
        raise NotImplementedError

    @Slot()
    def run(self) -> None:
        try:
            result = self.work()
        except Exception as exc:  # noqa: BLE001 - report every failure to the GUI
            log.exception("Background task %s failed", type(self).__name__)
            self.failed.emit(friendly_message(exc))
        else:
            self.succeeded.emit(result)


class TaskRunner(QObject):
    """Runs one Worker at a time on its own QThread and cleans up afterwards."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._worker: Worker | None = None
        self._threads: set[QThread] = set()

    @property
    def running(self) -> bool:
        return self._worker is not None

    def start(self, worker: Worker, on_success, on_error, on_progress=None) -> None:
        """Start ``worker``. Callbacks must be bound methods of a QObject (GUI thread)."""
        if self.running:
            raise RuntimeError("A task is already running.")
        thread = QThread()
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.succeeded.connect(on_success)
        worker.failed.connect(on_error)
        if on_progress is not None:
            worker.progress.connect(on_progress)
        worker.succeeded.connect(self._done_ok)
        worker.failed.connect(self._done_error)
        worker.succeeded.connect(thread.quit)
        worker.failed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(self._reap)
        self._threads.add(thread)
        self._worker = worker
        thread.start()

    def cancel(self) -> None:
        if self._worker is not None:
            self._worker.cancel()

    @Slot(object)
    def _done_ok(self, _result: object) -> None:
        self._worker = None

    @Slot(str)
    def _done_error(self, _message: str) -> None:
        self._worker = None

    @Slot()
    def _reap(self) -> None:
        for thread in [t for t in self._threads if t.isFinished()]:
            thread.wait()
            self._threads.discard(thread)
            thread.deleteLater()

    def shutdown(self) -> None:
        """Cancel and wait (used when the window closes)."""
        self.cancel()
        for thread in list(self._threads):
            thread.quit()
            thread.wait(5000)