"""Background workers for checking and downloading Cinora app updates."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from cinora.services.updater import (
    BuildInfo,
    ReleaseAssetInfo,
    UpdateCheckResult,
    check_for_updates,
    download_update,
)
from cinora.workers.base import Worker


class CheckUpdateWorker(Worker):
    """Checks GitHub Releases off the GUI thread."""

    def __init__(
        self,
        current_version: str,
        *,
        local_build: BuildInfo | None = None,
        installed_fingerprint: dict[str, Any] | None = None,
    ) -> None:
        super().__init__()
        self._current_version = current_version
        self._local_build = local_build
        self._installed_fp = installed_fingerprint

    def work(self) -> UpdateCheckResult:
        return check_for_updates(
            self._current_version,
            local_build=self._local_build,
            installed_fingerprint=self._installed_fp,
        )


class DownloadUpdateWorker(Worker):
    """Downloads and SHA-256 verifies the updated Cinora-Setup.exe installer."""

    def __init__(self, asset: ReleaseAssetInfo, updates_dir: Path) -> None:
        super().__init__()
        self._asset = asset
        self._updates_dir = updates_dir

    def work(self) -> Path:
        return download_update(
            self._asset,
            self._updates_dir,
            progress=self.report_progress,
            cancel=self.is_cancelled,
        )
