"""Application data locations (%LOCALAPPDATA%\\Cinora by default)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppPaths:
    """Directory layout for Cinora's own data. Never inside Downloads."""

    base: Path

    @classmethod
    def default(cls) -> "AppPaths":
        local = os.environ.get("LOCALAPPDATA")
        root = Path(local) if local else Path.home() / "AppData" / "Local"
        return cls(root / "Cinora")

    @property
    def database_dir(self) -> Path: return self.base / "database"
    @property
    def db_file(self) -> Path: return self.database_dir / "cinora.db"
    @property
    def logs_dir(self) -> Path: return self.base / "logs"
    @property
    def log_file(self) -> Path: return self.logs_dir / "cinora.log"
    @property
    def backups_dir(self) -> Path: return self.base / "backups"
    @property
    def config_dir(self) -> Path: return self.base / "config"
    @property
    def categories_file(self) -> Path: return self.config_dir / "categories.json"
    @property
    def rules_file(self) -> Path: return self.config_dir / "rules.json"

    def ensure(self) -> None:
        """Create all directories."""
        for d in (self.database_dir, self.logs_dir, self.backups_dir, self.config_dir):
            d.mkdir(parents=True, exist_ok=True)
