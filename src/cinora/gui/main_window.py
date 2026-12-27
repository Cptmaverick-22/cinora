"""MainWindow: AI Studio v2.1 shell, responsive rail, Win11 DWM sync & App Updater."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl, Slot
from PySide6.QtGui import QCloseEvent, QDesktopServices, QResizeEvent
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMainWindow, QMessageBox, QWidget

from cinora.config import APP_NAME, APP_TAGLINE, APP_VERSION
from cinora.context import AppContext
from cinora.database.connection import utc_now
from cinora.gui.pages.dashboard import DashboardPage
from cinora.gui.pages.duplicates import DuplicatesPage
from cinora.gui.pages.history import HistoryPage
from cinora.gui.pages.organiser import OrganiserPage
from cinora.gui.pages.settings import SettingsPage
from cinora.gui.theme import (
    RESPONSIVE_BREAKPOINT_W,
    THEME_MODES,
    apply_theme,
    get_palette,
    resolve_theme,
)
from cinora.gui.widgets.animated_stack import AnimatedStackedWidget
from cinora.gui.widgets.badges import ToastBanner
from cinora.gui.widgets.sidebar import Sidebar
from cinora.services.updater import (
    SETTING_CHECK_ON_STARTUP,
    SETTING_INSTALLED_FP,
    SETTING_LAST_CHECKED,
    SETTING_PENDING_FP,
    UpdateCheckResult,
    UpdateStatus,
    launch_installer,
    read_fingerprint,
    save_fingerprint,
)
from cinora.workers.base import TaskRunner
from cinora.workers.monitor_worker import MonitorController
from cinora.workers.updater_worker import CheckUpdateWorker, DownloadUpdateWorker

log = logging.getLogger(__name__)


def _apply_windows_titlebar_theme(hwnd: int, is_dark: bool) -> None:
    if sys.platform != "win32" or not hwnd:
        return
    try:
        import ctypes

        dwmapi = ctypes.windll.dwmapi
        value = ctypes.c_int(1 if is_dark else 0)
        res = dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd), 20, ctypes.byref(value), ctypes.sizeof(value)
        )
        if res != 0:
            dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd), 19, ctypes.byref(value), ctypes.sizeof(value)
            )
    except Exception:  # noqa: BLE001
        pass


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self._ctx = ctx
        self._updater_runner = TaskRunner(self)
        self._latest_update: UpdateCheckResult | None = None
        self._silent_update_check = False

        self.setWindowTitle(f"{APP_NAME} — {APP_TAGLINE}")
        self.resize(1220, 760)
        self.setMinimumSize(780, 560)

        self.dashboard = DashboardPage(ctx)
        self.organiser = OrganiserPage(ctx)
        self.duplicates = DuplicatesPage(ctx)
        self.history = HistoryPage(ctx)
        self.settings = SettingsPage(ctx)
        self._pages = (
            self.dashboard,
            self.organiser,
            self.duplicates,
            self.history,
            self.settings,
        )

        self._stack = AnimatedStackedWidget()
        for page in self._pages:
            self._stack.addWidget(page)

        self.monitor = MonitorController(ctx, self)
        self.monitor.status_changed.connect(self._on_monitor_status_changed)
        self.monitor.file_organised.connect(self._on_auto_organised)
        self.monitor.error_occurred.connect(self._on_monitor_error)

        self.dashboard.monitoring_toggle_requested.connect(self._on_dashboard_monitor_toggle)
        self.dashboard.navigate_requested.connect(self._navigate_from_child)
        self.dashboard.history_session_requested.connect(self._open_history_session)
        self.organiser.folder_changed.connect(self._on_folder_changed_from_organiser)
        self.organiser.organised.connect(self._on_data_mutated)
        self.history.history_changed.connect(self._on_data_mutated)
        self.settings.folder_changed.connect(self._on_folder_changed_from_settings)
        self.settings.theme_changed.connect(self._apply_theme)
        self.settings.classifier_changed.connect(self._on_classifier_changed)
        self.settings.monitoring_changed.connect(self._on_monitoring_setting_changed)
        self.settings.check_updates_requested.connect(lambda: self.check_for_updates(silent=False))
        self.settings.download_update_requested.connect(self._download_update)
        self.settings.cancel_update_requested.connect(self._updater_runner.cancel)
        self.settings.view_release_notes_requested.connect(self._open_release_notes)

        self._sidebar = Sidebar()
        self._sidebar.page_selected.connect(self._show_page)
        self._sidebar.theme_cycled.connect(self._toggle_theme)
        self._sidebar.update_clicked.connect(self._open_settings_updates)
        self._sidebar.set_theme_mode(ctx.theme)
        self._sidebar.set_active_index(0, animate=False)

        central = QWidget()
        central.setObjectName("MainShell")
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._sidebar)
        row.addWidget(self._stack, 1)
        self.setCentralWidget(central)

        self._toast = ToastBanner(central)
        for page in self._pages:
            page.toast_requested.connect(self.show_toast)

        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.styleHints().colorSchemeChanged.connect(self._on_system_color_scheme_changed)

        self._sync_child_themes(ctx.theme)

        if ctx.auto_monitor:
            self.monitor.start()
        else:
            self._on_monitor_status_changed("Off")

        QTimer.singleShot(0, self.dashboard.refresh)
        if ctx.settings.get(SETTING_CHECK_ON_STARTUP, "false").lower() == "true":
            QTimer.singleShot(1500, lambda: self.check_for_updates(silent=True))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        _apply_windows_titlebar_theme(int(self.winId()), resolve_theme(self._ctx.theme) == "dark")

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._sidebar.set_compact(event.size().width() < RESPONSIVE_BREAKPOINT_W)
        if self._toast.isVisible():
            self._toast.reposition()

    def show_toast(self, message: str, tone: str = "info") -> None:
        self._toast.show_message(message, tone=tone)

    def _navigate_from_child(self, index: int) -> None:
        self._sidebar.set_active_index(index, animate=True)
        self._show_page(index)

    def _open_history_session(self, op_id: int) -> None:
        self._navigate_from_child(3)
        self.history.select_operation(op_id)

    def _open_settings_updates(self) -> None:
        self._navigate_from_child(4)
        self.settings._tabs.setCurrentIndex(0)

    def _show_page(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        if index == 0:
            self.dashboard.ensure_fresh()
        elif index == 3:
            self.history.ensure_fresh()
        elif index == 4:
            self.settings.refresh()

    # --- App Updater wiring ---
    def check_for_updates(self, *, silent: bool = False) -> None:
        if self._updater_runner.running:
            return
        self._silent_update_check = silent
        self.settings.set_update_checking(True)
        installed_fp = read_fingerprint(self._ctx.settings, SETTING_INSTALLED_FP)
        self._updater_runner.start(
            CheckUpdateWorker(APP_VERSION, installed_fingerprint=installed_fp),
            self._on_update_checked,
            self._on_update_error,
        )

    @Slot(object)
    def _on_update_checked(self, result: UpdateCheckResult) -> None:
        try:
            self._ctx.settings.set(SETTING_LAST_CHECKED, utc_now())
            # Baseline fingerprint on first UP_TO_DATE check so subsequent same-version asset edits trigger!
            if (
                result.status is UpdateStatus.UP_TO_DATE
                and result.latest is not None
                and result.latest.version == APP_VERSION
                and read_fingerprint(self._ctx.settings, SETTING_INSTALLED_FP) is None
            ):
                save_fingerprint(
                    self._ctx.settings, SETTING_INSTALLED_FP, result.latest.to_fingerprint()
                )
        except Exception:  # noqa: BLE001
            log.exception("Could not persist update metadata")

        self._latest_update = result
        self.settings.set_update_result(result)

        if result.has_update and result.latest is not None:
            label = (
                f"Update: v{result.latest.version}"
                if result.status is UpdateStatus.UPDATE_AVAILABLE
                else f"Updated build: v{result.latest.version}"
            )
            self._sidebar.set_update_available(label)
            self.show_toast(result.reason, tone="update")
        else:
            self._sidebar.set_update_available("")
            if not self._silent_update_check:
                self.show_toast(result.reason, tone="success")

    @Slot(str)
    def _on_update_error(self, message: str) -> None:
        self.settings.set_update_downloading(False)
        self.settings.set_update_error(message)
        if not self._silent_update_check:
            self.show_toast(message, tone="warning")

    def _download_update(self) -> None:
        if (
            self._updater_runner.running
            or self._latest_update is None
            or self._latest_update.latest is None
        ):
            return
        updates_dir = self._ctx.paths.base / "updates"
        self.settings.set_update_downloading(True, 0, f"Downloading {self._latest_update.latest.asset_name}…")
        self._updater_runner.start(
            DownloadUpdateWorker(self._latest_update.latest, updates_dir),
            self._on_update_downloaded,
            self._on_update_error,
            self._on_update_progress,
        )

    @Slot(int, int, str)
    def _on_update_progress(self, current: int, total: int, message: str) -> None:
        pct = int(round((current / max(total, 1)) * 100))
        self.settings.set_update_downloading(True, pct, message)

    @Slot(object)
    def _on_update_downloaded(self, installer_path: Path) -> None:
        self.settings.set_update_downloading(False)
        if self._latest_update and self._latest_update.latest:
            try:
                save_fingerprint(
                    self._ctx.settings,
                    SETTING_PENDING_FP,
                    self._latest_update.latest.to_fingerprint(),
                )
            except Exception:  # noqa: BLE001
                log.exception("Could not save pending update fingerprint")

        answer = QMessageBox.question(
            self,
            "Install Update",
            f"Verified installer downloaded:\n{installer_path.name}\n\n"
            "Launch the installer now and close Cinora to upgrade in place?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer == QMessageBox.StandardButton.Yes:
            try:
                launch_installer(installer_path)
                self.close()
            except Exception as exc:  # noqa: BLE001
                log.exception("Could not launch installer")
                self.show_toast(f"Could not launch installer: {exc}", tone="error")
        else:
            self.show_toast(f"Saved verified installer to {installer_path.name}.", tone="info")

    def _open_release_notes(self) -> None:
        if self._latest_update and self._latest_update.latest:
            QDesktopServices.openUrl(QUrl(self._latest_update.latest.html_url))

    # --- Monitoring & data wiring ---
    def _on_monitor_status_changed(self, status: str) -> None:
        self.dashboard.set_monitoring_status(status)
        self._sidebar.set_monitoring_active(status == "Active")

    def _on_dashboard_monitor_toggle(self) -> None:
        if not self.monitor.is_running:
            self._ctx.auto_monitor = True
            try:
                self._ctx.settings.set("auto_monitor", "true")
            except Exception:  # noqa: BLE001
                log.exception("Could not save auto_monitor setting")
            self.monitor.start()
            self.settings.refresh()
        else:
            self.monitor.toggle_pause()

    def _on_monitoring_setting_changed(self, enabled: bool) -> None:
        self.monitor.set_enabled(enabled)

    def _on_auto_organised(self, _result: object) -> None:
        self._on_data_mutated()

    def _on_monitor_error(self, message: str) -> None:
        log.warning("Monitor warning: %s", message)

    def _on_folder_changed_from_organiser(self) -> None:
        self.dashboard.folder_changed()
        self.duplicates.folder_changed()
        self.settings.refresh()
        self.monitor.refresh_config()

    def _on_folder_changed_from_settings(self) -> None:
        self.dashboard.folder_changed()
        self.organiser.folder_changed_externally()
        self.duplicates.folder_changed()
        self.monitor.refresh_config()

    def _on_classifier_changed(self) -> None:
        self.dashboard.mark_dirty()
        self.organiser.folder_changed_externally()
        self.monitor.refresh_config()

    def _on_data_mutated(self) -> None:
        self.dashboard.mark_dirty()
        self.history.mark_dirty()
        if self._stack.currentIndex() == 0:
            self.dashboard.refresh()
        elif self._stack.currentIndex() == 3:
            self.history.refresh()

    def _sync_child_themes(self, mode: str) -> None:
        effective = resolve_theme(mode)
        palette = get_palette(effective)
        self._sidebar.apply_palette(palette)
        self._toast.apply_palette(palette)
        for page in self._pages:
            page.apply_palette(palette)
        if self.isVisible():
            _apply_windows_titlebar_theme(int(self.winId()), palette.is_dark)

    def _toggle_theme(self) -> None:
        idx = THEME_MODES.index(self._ctx.theme) if self._ctx.theme in THEME_MODES else 0
        next_theme = THEME_MODES[(idx + 1) % len(THEME_MODES)]
        self._apply_theme(next_theme)

    def _on_system_color_scheme_changed(self, _scheme: object) -> None:
        if self._ctx.theme == "auto":
            app = QApplication.instance()
            if isinstance(app, QApplication):
                apply_theme(app, "auto")
            self._sync_child_themes("auto")

    def _apply_theme(self, theme: str) -> None:
        self._ctx.theme = theme
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_theme(app, theme)
        self._sidebar.set_theme_mode(theme)
        self._sync_child_themes(theme)
        self.settings.refresh()
        try:
            self._ctx.settings.set("theme", theme)
        except Exception:  # noqa: BLE001
            log.exception("Could not save the theme setting")

    def closeEvent(self, event: QCloseEvent) -> None:
        self._stack.stop_transition()
        self._sidebar.stop_animations()
        self._toast.stop()
        app = QApplication.instance()
        if isinstance(app, QApplication):
            try:
                app.styleHints().colorSchemeChanged.disconnect(self._on_system_color_scheme_changed)
            except (RuntimeError, TypeError):
                pass
        self._updater_runner.shutdown()
        self.monitor.shutdown()
        self.dashboard.shutdown()
        self.organiser.shutdown()
        self.duplicates.shutdown()
        self.history.shutdown()
        self.settings.shutdown()
        super().closeEvent(event)
