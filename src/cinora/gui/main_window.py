"""Main window: sidebar navigation, animated stacked pages, live theme & monitoring."""
from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMainWindow, QWidget

from cinora.config import APP_NAME, APP_TAGLINE
from cinora.context import AppContext
from cinora.gui.pages.dashboard import DashboardPage
from cinora.gui.pages.duplicates import DuplicatesPage
from cinora.gui.pages.history import HistoryPage
from cinora.gui.pages.organiser import OrganiserPage
from cinora.gui.pages.settings import SettingsPage
from cinora.gui.theme import THEME_MODES, apply_theme, resolve_theme
from cinora.gui.widgets.animated_stack import AnimatedStackedWidget
from cinora.gui.widgets.sidebar import Sidebar
from cinora.workers.monitor_worker import MonitorController

log = logging.getLogger(__name__)

NAV_ITEMS = [
    ("dashboard", "Dashboard"),
    ("organiser", "Organiser"),
    ("duplicates", "Duplicates"),
    ("history", "History"),
    ("settings", "Settings"),
]


def _apply_windows_titlebar_theme(hwnd: int, is_dark: bool) -> None:
    """Sync Windows 10/11 native titlebar chrome with Cinora's effective theme."""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        import ctypes

        dwmapi = ctypes.windll.dwmapi
        value = ctypes.c_int(1 if is_dark else 0)
        # DWMWA_USE_IMMERSIVE_DARK_MODE (20 on Win10 20H1+/Win11; 19 on older Win10).
        res = dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd), 20, ctypes.byref(value), ctypes.sizeof(value)
        )
        if res != 0:
            dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd), 19, ctypes.byref(value), ctypes.sizeof(value)
            )
    except Exception:  # noqa: BLE001 - cosmetic only; never block window lifecycle
        pass


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self._ctx = ctx

        self.setWindowTitle(f"{APP_NAME} — {APP_TAGLINE}")
        self.resize(1140, 740)
        self.setMinimumSize(920, 620)

        self.dashboard = DashboardPage(ctx)
        self.organiser = OrganiserPage(ctx)
        self.duplicates = DuplicatesPage(ctx)
        self.history = HistoryPage(ctx)
        self.settings = SettingsPage(ctx)

        self._stack = AnimatedStackedWidget()
        self._stack.setObjectName("Content")
        for page in (
            self.dashboard,
            self.organiser,
            self.duplicates,
            self.history,
            self.settings,
        ):
            self._stack.addWidget(page)

        self.monitor = MonitorController(ctx, self)
        self.monitor.status_changed.connect(self._on_monitor_status_changed)
        self.monitor.file_organised.connect(self._on_auto_organised)
        self.monitor.error_occurred.connect(self._on_monitor_error)

        self.dashboard.monitoring_toggle_requested.connect(self._on_dashboard_monitor_toggle)
        self.dashboard.navigate_requested.connect(self._navigate_from_child)
        self.organiser.folder_changed.connect(self._on_folder_changed_from_organiser)
        self.organiser.organised.connect(self._on_data_mutated)
        self.history.history_changed.connect(self._on_data_mutated)
        self.settings.folder_changed.connect(self._on_folder_changed_from_settings)
        self.settings.theme_changed.connect(self._apply_theme)
        self.settings.classifier_changed.connect(self._on_classifier_changed)
        self.settings.monitoring_changed.connect(self._on_monitoring_setting_changed)

        self._sidebar = Sidebar(NAV_ITEMS)
        self._sidebar.page_selected.connect(self._show_page)
        self._sidebar.theme_toggled.connect(self._toggle_theme)
        self._sidebar.set_theme_name(ctx.theme)
        self._sidebar.select(0, animate=False)

        central = QWidget()
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._sidebar)
        row.addWidget(self._stack, 1)
        self.setCentralWidget(central)

        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.styleHints().colorSchemeChanged.connect(self._on_system_color_scheme_changed)

        self._sync_child_themes(ctx.theme)

        if ctx.auto_monitor:
            self.monitor.start()
        else:
            self._on_monitor_status_changed("Off")

        QTimer.singleShot(0, self.dashboard.refresh)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        _apply_windows_titlebar_theme(int(self.winId()), resolve_theme(self._ctx.theme) == "dark")

    def _navigate_from_child(self, index: int) -> None:
        self._sidebar.select(index, animate=True)
        self._show_page(index)

    def _show_page(self, index: int) -> None:
        previous = self._stack.currentIndex()
        if index != previous:
            self._stack.transition_to(index, animate=True)
        if index == 0:
            self.dashboard.ensure_fresh()
        elif index == 3:
            self.history.ensure_fresh()
        elif index == 4:
            self.settings.refresh()

    def _on_monitor_status_changed(self, status: str) -> None:
        self.dashboard.set_monitoring_status(status)
        self._sidebar.set_monitoring_status(status)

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
        self._sidebar.set_theme(effective)
        self.dashboard.set_theme(effective)
        self.organiser.set_theme(effective)
        self.duplicates.set_theme(effective)
        self.history.set_theme(effective)
        self.settings.set_theme(effective)
        if self.isVisible():
            _apply_windows_titlebar_theme(int(self.winId()), effective == "dark")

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
        self._sidebar.set_theme_name(theme)
        self._sync_child_themes(theme)
        self.settings.refresh()
        try:
            self._ctx.settings.set("theme", theme)
        except Exception:  # noqa: BLE001 - theme still changes for this session
            log.exception("Could not save the theme setting")

    def closeEvent(self, event: QCloseEvent) -> None:
        self._stack.stop_transition()
        self._sidebar.stop_animations()
        app = QApplication.instance()
        if isinstance(app, QApplication):
            try:
                app.styleHints().colorSchemeChanged.disconnect(self._on_system_color_scheme_changed)
            except (RuntimeError, TypeError):
                pass
        self.monitor.shutdown()
        self.dashboard.shutdown()
        self.organiser.shutdown()
        self.duplicates.shutdown()
        self.history.shutdown()
        self.settings.shutdown()
        super().closeEvent(event)
