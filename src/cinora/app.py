"""Application start-up: single-instance guard, DB, recovery, theme & main window."""
from __future__ import annotations

import logging
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from cinora.config import (
    APP_MUTEX_NAME,
    APP_NAME,
    APP_TAGLINE,
    APP_USER_MODEL_ID,
    APP_VERSION,
)
from cinora.context import AppContext
from cinora.database.connection import DatabaseError, backup_database, open_database
from cinora.database.repositories import SettingsRepository
from cinora.gui.icons import AVAILABLE_ICONS, icon_pixmap, resource_path
from cinora.gui.main_window import MainWindow
from cinora.gui.theme import THEME_MODES, apply_theme
from cinora.services.config_store import load_classifier
from cinora.services.history_manager import HistoryManager
from cinora.services.recovery import recover_incomplete
from cinora.services.updater import promote_pending_fingerprint
from cinora.utils.logging import setup_logging
from cinora.utils.paths import AppPaths
from cinora.utils.windows import get_downloads_dir

log = logging.getLogger(__name__)
_ERROR_ALREADY_EXISTS = 183


def _app_icon_path() -> Path | None:
    for rel in ("resources/cinora.ico", "resources/cinora.png", "resources/cinora.svg"):
        candidate = resource_path(rel)
        if candidate.exists():
            return candidate
    return None


def _log_uncaught(exc_type, exc, tb) -> None:
    log.critical("Uncaught exception", exc_info=(exc_type, exc, tb))


def _set_windows_app_id() -> None:
    """Ensure Windows taskbar pins/groups Cinora with its own icon and identity."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:  # noqa: BLE001
        pass


def _acquire_single_instance_mutex() -> int | None:
    """Create a Windows named mutex; returns handle or None if already running."""
    if sys.platform != "win32":
        return 1
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, APP_MUTEX_NAME)
        if not handle:
            return 1
        if kernel32.GetLastError() == _ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return None
        return int(handle)
    except Exception:  # noqa: BLE001
        return 1


def _release_mutex(handle: int | None) -> None:
    if sys.platform != "win32" or not handle or handle == 1:
        return
    try:
        import ctypes

        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(handle))
    except Exception:  # noqa: BLE001
        pass


def _focus_existing_window() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, f"{APP_NAME} — {APP_TAGLINE}")
        if hwnd:
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
    except Exception:  # noqa: BLE001
        pass


def _create_app() -> QApplication:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    existing = QApplication.instance()
    app = existing if isinstance(existing, QApplication) else QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(APP_NAME)
    app.setStyle("Fusion")
    icon_path = _app_icon_path()
    if icon_path is not None:
        app.setWindowIcon(QIcon(str(icon_path)))
    return app


def _run_smoke_test() -> int:
    """Verify frozen/dev app imports, SVG rendering, DB & MainWindow construction."""
    app = _create_app()
    for name in sorted(AVAILABLE_ICONS):
        if icon_pixmap(name, "#416FCB", size=18).isNull():
            print(f"Smoke test failed: icon '{name}' rendered null", file=sys.stderr)
            return 2

    with tempfile.TemporaryDirectory(prefix="cinora-smoke-") as tmp:
        base = Path(tmp)
        paths = AppPaths(base / "appdata")
        paths.ensure()
        downloads = base / "downloads"
        downloads.mkdir()
        opened = open_database(paths.db_file, paths.backups_dir)
        try:
            settings = SettingsRepository(opened.conn)
            registry, rules, classifier = load_classifier(paths)
            ctx = AppContext(
                paths,
                opened.conn,
                settings,
                HistoryManager(opened.conn),
                classifier,
                downloads,
                "light",
                registry=registry,
                rules=rules,
            )
            apply_theme(app, "light")
            window = MainWindow(ctx)
            app.processEvents()
            window.close()
        finally:
            opened.conn.close()
    print(f"{APP_NAME} {APP_VERSION} smoke test OK ({len(AVAILABLE_ICONS)} icons verified)")
    return 0


def run(argv: list[str] | None = None) -> int:
    """Start Cinora and return the exit code."""
    args = sys.argv[1:] if argv is None else list(argv)
    if "--version" in args:
        print(f"{APP_NAME} {APP_VERSION}")
        return 0
    if "--smoke-test" in args:
        return _run_smoke_test()

    _set_windows_app_id()
    mutex = _acquire_single_instance_mutex()
    if mutex is None:
        _focus_existing_window()
        return 0

    try:
        paths = AppPaths.default()
        paths.ensure()
        setup_logging(paths.log_file)
        sys.excepthook = _log_uncaught
        app = _create_app()

        try:
            opened = open_database(paths.db_file, paths.backups_dir)
        except DatabaseError as exc:
            log.exception("Database could not be opened")
            QMessageBox.critical(
                None, APP_NAME, f"Cinora could not open its history database.\n\n{exc}"
            )
            return 1

        notices: list[str] = []
        if opened.quarantined is not None:
            notices.append(
                "The history database was damaged. The damaged file was kept aside"
                + (
                    " and a backup was restored."
                    if opened.restored_from
                    else " and a new, empty history was started."
                )
            )
        recovery = recover_incomplete(opened.conn)
        if recovery.needed_recovery:
            notices.append(
                "Cinora was closed during a previous operation. Its history was checked "
                "and repaired. No files were changed by this check."
            )

        settings = SettingsRepository(opened.conn)
        promote_pending_fingerprint(settings, APP_VERSION)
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
    finally:
        _release_mutex(mutex)
