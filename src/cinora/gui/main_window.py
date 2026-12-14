"""Main window: sidebar navigation, stacked pages, smooth transitions & monitoring."""
from __future__ import annotations

import logging

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QTimer
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QWidget,
)

from cinora.config import APP_NAME, APP_TAGLINE
from cinora.context import AppContext
from cinora.gui.pages.dashboard import DashboardPage
from cinora.gui.pages.duplicates import DuplicatesPage
from cinora.gui.pages.history import HistoryPage
from cinora.gui.pages.organiser import OrganiserPage
from cinora.gui.pages.settings import SettingsPage
from cinora.gui.theme import THEME_MODES, apply_theme
from cinora.gui.widgets.sidebar import Sidebar
from cinora.workers.monitor_worker import MonitorController

log = logging.getLogger(__name__)

NAV_ITEMS = [
    ("🏠", "Dashboard"),
    ("🗂️", "Organiser"),
    ("📑", "Duplicates"),
    ("🕘", "History"),
    ("⚙️", "Settings"),
]


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self._ctx = ctx
        self._page_anim: QPropertyAnimation | None = None
        self._anim_target: QWidget | None = None

        self.setWindowTitle(f"{APP_NAME} — {APP_TAGLINE}")
        self.resize(1120, 720)
        self.setMinimumSize(900, 600)

        self.dashboard = DashboardPage(ctx)
        self.organiser = OrganiserPage(ctx)
        self.duplicates = DuplicatesPage(ctx)
        self.history = HistoryPage(ctx)
        self.settings = SettingsPage(ctx)

        self._stack = QStackedWidget()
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
        self.monitor.status_changed.connect(self.dashboard.set_monitoring_status)
        self.monitor.file_organised.connect(self._on_auto_organised)
        self.monitor.error_occurred.connect(self._on_monitor_error)

        self.dashboard.monitoring_toggle_requested.connect(self._on_dashboard_monitor_toggle)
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
        self._sidebar.select(0)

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

        if ctx.auto_monitor:
            self.monitor.start()
        else:
            self.dashboard.set_monitoring_status("Off")

        QTimer.singleShot(0, self.dashboard.refresh)

    def _animate_page(self, page: QWidget) -> None:
        if self._page_anim is not None:
            self._page_anim.stop()
            self._page_anim = None
        if self._anim_target is not None:
            self._anim_target.setGraphicsEffect(None)
            self._anim_target = None

        effect = QGraphicsOpacityEffect(page)
        effect.setOpacity(0.0)
        page.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(150)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def _cleanup() -> None:
            if self._anim_target is page:
                page.setGraphicsEffect(None)
                self._anim_target = None
            if self._page_anim is anim:
                self._page_anim = None

        anim.finished.connect(_cleanup)
        self._anim_target = page
        self._page_anim = anim
        anim.start()

    def _show_page(self, index: int) -> None:
        previous = self._stack.currentIndex()
        self._stack.setCurrentIndex(index)
        if index != previous:
            current = self._stack.currentWidget()
            if current is not None:
                self._animate_page(current)
        if index == 0:
            self.dashboard.refresh()
        elif index == 3:
            self.history.refresh()
        elif index == 4:
            self.settings.refresh()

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
        self.dashboard.refresh()
        self.organiser.folder_changed_externally()
        self.monitor.refresh_config()

    def _on_data_mutated(self) -> None:
        self.dashboard.refresh()
        self.history.refresh()

    def _toggle_theme(self) -> None:
        idx = THEME_MODES.index(self._ctx.theme) if self._ctx.theme in THEME_MODES else 0
        next_theme = THEME_MODES[(idx + 1) % len(THEME_MODES)]
        self._apply_theme(next_theme)

    def _on_system_color_scheme_changed(self, _scheme: object) -> None:
        if self._ctx.theme == "auto":
            app = QApplication.instance()
            if isinstance(app, QApplication):
                apply_theme(app, "auto")

    def _apply_theme(self, theme: str) -> None:
        self._ctx.theme = theme
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_theme(app, theme)
        self._sidebar.set_theme_name(theme)
        self.settings.refresh()
        try:
            self._ctx.settings.set("theme", theme)
        except Exception:  # noqa: BLE001 - theme still changes for this session
            log.exception("Could not save the theme setting")

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._page_anim is not None:
            self._page_anim.stop()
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
        super().closeEvent(event)
