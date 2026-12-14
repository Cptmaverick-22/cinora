"""Qt controller bridging FolderWatcher events safely onto the GUI thread."""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from cinora.config import DEFAULT_STABILITY_CHECKS, DEFAULT_STABILITY_INTERVAL_SECONDS
from cinora.context import AppContext
from cinora.services.watcher import FolderWatcher

log = logging.getLogger(__name__)


class MonitorController(QObject):
    """Owns the background FolderWatcher and notifies the GUI of changes."""

    status_changed = Signal(str)
    file_organised = Signal(object)
    error_occurred = Signal(str)

    def __init__(self, ctx: AppContext, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._watcher = FolderWatcher(
            ctx.root,
            ctx.paths.db_file,
            ctx.classifier,
            verify_hash=ctx.verify_hash,
            stability_checks=DEFAULT_STABILITY_CHECKS,
            stability_interval=self._read_interval(),
            on_moved=self.file_organised.emit,
            on_error=self.error_occurred.emit,
        )

    def _read_interval(self) -> float:
        raw = self._ctx.settings.get("monitor_interval")
        if raw is None:
            return DEFAULT_STABILITY_INTERVAL_SECONDS
        try:
            return max(0.25, float(raw))
        except ValueError:
            return DEFAULT_STABILITY_INTERVAL_SECONDS

    @property
    def is_running(self) -> bool:
        return self._watcher.is_running

    @property
    def is_paused(self) -> bool:
        return self._watcher.is_paused

    @property
    def status_label(self) -> str:
        return self._watcher.status_label

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            self.start()
        else:
            self.stop()

    def start(self) -> None:
        try:
            self._watcher.update_settings(
                root=self._ctx.root,
                classifier=self._ctx.classifier,
                verify_hash=self._ctx.verify_hash,
            )
            self._watcher.start()
            self.status_changed.emit(self._watcher.status_label)
        except OSError as exc:
            log.exception("Failed to start automatic monitoring")
            self.error_occurred.emit(str(exc))
            self.status_changed.emit("Off")

    def stop(self) -> None:
        self._watcher.stop()
        self.status_changed.emit(self._watcher.status_label)

    def pause(self) -> None:
        if self._watcher.is_running:
            self._watcher.pause()
            self.status_changed.emit(self._watcher.status_label)

    def resume(self) -> None:
        if self._watcher.is_running:
            self._watcher.resume()
            self.status_changed.emit(self._watcher.status_label)

    def toggle_pause(self) -> None:
        if not self._watcher.is_running:
            self.start()
        elif self._watcher.is_paused:
            self.resume()
        else:
            self.pause()

    def refresh_config(self) -> None:
        self._watcher.update_settings(
            root=self._ctx.root,
            classifier=self._ctx.classifier,
            verify_hash=self._ctx.verify_hash,
        )

    def shutdown(self) -> None:
        self._watcher.stop()
