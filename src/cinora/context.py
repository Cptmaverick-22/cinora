"""Objects shared by the GUI: paths, database connection and current choices."""
from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from cinora.core.categories import CategoryRegistry
from cinora.core.classifier import Classifier
from cinora.core.rules import SortRule
from cinora.database.connection import connect
from cinora.database.repositories import SettingsRepository
from cinora.services.history_manager import HistoryManager
from cinora.utils.paths import AppPaths


@dataclass
class AppContext:
    """Created once at startup. ``conn`` may only be used on the GUI thread."""

    paths: AppPaths
    conn: sqlite3.Connection
    settings: SettingsRepository
    history: HistoryManager
    classifier: Classifier
    root: Path
    theme: str = "auto"
    verify_hash: bool = True
    auto_monitor: bool = False
    registry: CategoryRegistry = field(default_factory=CategoryRegistry)
    rules: list[SortRule] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.registry = self.classifier.registry
        self.rules = list(self.classifier.rules)

    def open_worker_connection(self) -> sqlite3.Connection:
        """Open a dedicated SQLite connection for a background worker thread."""
        return connect(self.paths.db_file)

    def reload_classifier(
        self,
        registry: CategoryRegistry | None = None,
        rules: Sequence[SortRule] | None = None,
    ) -> None:
        """Rebuild the active classifier after category or rule changes."""
        new_registry = self.registry if registry is None else registry
        new_rules = list(self.rules if rules is None else rules)
        self.classifier = Classifier(new_registry, new_rules)
        self.registry = new_registry
        self.rules = new_rules
