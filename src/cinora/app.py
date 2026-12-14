"""Application start-up: database, recovery, theme and main window."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from cinora.config import APP_NAME
from cinora.context import AppContext
from cinora.database.connection import DatabaseError, backup_database, open_database
from cinora.database.repositories import SettingsRepository
from cinora.gui.main_window import MainWindow
from cinora.gui.theme import THEME_MODES, apply_theme
from cinora.services.config_store import load_classifier
from cinora.services.history_manager import HistoryManager
from cinora.services.recovery import recover_incomplete
from cinora.utils.logging import setup_logging
from cinora.utils.paths import AppPaths
from cinora.utils.windows import get_downloads_dir

log = logging.getLogger(__name__)


def _app_icon_path() -> Path | None:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    for rel in ("resources/cinora.ico", "resources/cinora.png", "resources/cinora.svg"):
        candidate = base / rel
        if candidate.exists():
            return candidate
    return None


def _log_uncaught(exc_type, exc, tb) -> None:
    log.critical("Uncaught exception", exc_info=(exc_type, exc, tb))


def run() -> int:
    """Start Cinora and return the exit code."""
    paths = AppPaths.default()
    paths.ensure()
    setup_logging(paths.log_file)
    sys.excepthook = _log_uncaught
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    app.setStyle("Fusion")
    icon_path = _app_icon_path()
    if icon_path is not None:
        app.setWindowIcon(QIcon(str(icon_path)))

    try:
        opened = open_database(paths.db_file, paths.backups_dir)
    except DatabaseError as exc:
        log.exception("Database could not be opened")
        QMessageBox.critical(None, APP_NAME, f"Cinora could not open its history database.\n\n{exc}")
        return 1

    notices: list[str] = []
    if opened.quarantined is not None:
        notices.append("The history database was damaged. The damaged file was kept aside"
                       + (" and a backup was restored." if opened.restored_from else
                          " and a new, empty history was started."))
    recovery = recover_incomplete(opened.conn)
    if recovery.needed_recovery:
        notices.append("Cinora was closed during a previous operation. Its history was checked "
                       "and repaired. No files were changed by this check.")

    settings = SettingsRepository(opened.conn)
    theme = settings.get("theme", "auto")
    if theme not in THEME_MODES:
        theme = "auto"
    saved = settings.get("downloads_dir")
    root = Path(saved) if saved else get_downloads_dir()
    verify_hash = settings.get("verify_hash", "true").lower() != "false"
    auto_monitor = settings.get("auto_monitor", "false").lower() == "true"
    registry, rules, classifier = load_classifier(paths)
    ctx = AppContext(
        paths,
        opened.conn,
        settings,
        HistoryManager(opened.conn),
        classifier,
        root,
        theme,
        verify_hash=verify_hash,
        auto_monitor=auto_monitor,
        registry=registry,
        rules=rules,
    )
    apply_theme(app, theme)

    window = MainWindow(ctx)
    window.show()
    if notices:
        QMessageBox.information(window, APP_NAME, "\n\n".join(notices))
    code = app.exec()

    try:
        backup_database(opened.conn, paths.backups_dir)
    except Exception:  # noqa: BLE001 - never block exit on a backup problem
        log.exception("Backup at exit failed")
    opened.conn.close()
    return code