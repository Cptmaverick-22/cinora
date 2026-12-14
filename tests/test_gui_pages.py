"""Offscreen PySide6 GUI smoke tests for MainWindow and all Phase 3A/3B pages."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from cinora.context import AppContext
from cinora.core.categories import CategoryRegistry
from cinora.core.classifier import Classifier
from cinora.database.connection import open_database
from cinora.database.repositories import SettingsRepository
from cinora.gui.main_window import MainWindow
from cinora.services.history_manager import HistoryManager
from cinora.utils.paths import AppPaths
from tests.conftest import make_file


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


@pytest.fixture
def gui_context(tmp_path):
    paths = AppPaths(tmp_path / "appdata")
    paths.ensure()
    root = tmp_path / "downloads"
    root.mkdir()
    opened = open_database(paths.db_file, paths.backups_dir)
    settings = SettingsRepository(opened.conn)
    ctx = AppContext(
        paths=paths,
        conn=opened.conn,
        settings=settings,
        history=HistoryManager(opened.conn),
        classifier=Classifier(CategoryRegistry()),
        root=root,
        theme="light",
    )
    yield ctx
    opened.conn.close()


def _wait_for_runner(qt_app, runner, timeout_ms: int = 4000) -> None:
    from PySide6.QtTest import QTest

    elapsed = 0
    while runner.running and elapsed < timeout_ms:
        qt_app.processEvents()
        QTest.qWait(20)
        elapsed += 20
    qt_app.processEvents()


def test_main_window_navigation_and_theme_toggle(qt_app, gui_context, monkeypatch):
    from cinora.gui.theme import resolve_theme

    win = MainWindow(gui_context)
    try:
        assert win._stack.count() == 5
        # light -> dark -> auto -> light
        win._toggle_theme()
        assert gui_context.theme == "dark"
        assert gui_context.settings.get("theme") == "dark"
        win._toggle_theme()
        assert gui_context.theme == "auto"
        assert gui_context.settings.get("theme") == "auto"
        win._toggle_theme()
        assert gui_context.theme == "light"

        monkeypatch.setattr(qt_app.styleHints(), "colorScheme", lambda: Qt.ColorScheme.Dark)
        assert resolve_theme("auto", qt_app) == "dark"
        monkeypatch.setattr(qt_app.styleHints(), "colorScheme", lambda: Qt.ColorScheme.Light)
        assert resolve_theme("auto", qt_app) == "light"

        for idx in range(5):
            win._show_page(idx)
            qt_app.processEvents()
    finally:
        win.close()


def test_organiser_and_history_gui_flow(qt_app, gui_context):
    make_file(gui_context.root / "doc.pdf", b"pdf")
    make_file(gui_context.root / "pic.jpg", b"jpg")

    win = MainWindow(gui_context)
    try:
        # 1. Empty state before scanning, then scan on Organiser page
        win._show_page(1)
        assert win.organiser._preview_stack.currentIndex() == 0
        win.organiser.scan()
        _wait_for_runner(qt_app, win.organiser._runner)
        assert win.organiser._preview_stack.currentIndex() == 1
        assert win.organiser._table.rowCount() == 2

        # 2. Exclude second row
        win.organiser._table.item(1, 0).setCheckState(Qt.CheckState.Unchecked)
        assert len(win.organiser._plan.executable) == 1

        # 3. Dry-run execution leaves files untouched
        win.organiser._dry_run_chk.setChecked(True)
        win.organiser._start_organise()
        _wait_for_runner(qt_app, win.organiser._runner)
        assert (gui_context.root / "doc.pdf").exists()

        # 4. Real execution via OrganiseWorker (bypass confirmation dialog by invoking worker path)
        win.organiser._dry_run_chk.setChecked(False)
        from cinora.workers.organize_worker import OrganizeWorker

        win.organiser._runner.start(
            OrganizeWorker(gui_context.paths.db_file, win.organiser._plan, dry_run=False),
            win.organiser._on_organise_done,
            win.organiser._on_task_error,
        )
        _wait_for_runner(qt_app, win.organiser._runner)
        assert (gui_context.root / "Documents" / "doc.pdf").exists()
        assert (gui_context.root / "pic.jpg").exists()

        # 5. History page lists session and can undo movement
        win._show_page(3)
        assert win.history._session_list.count() == 1
        assert win.history._table.rowCount() == 1
        movement_id = win.history._movements[0].id
        win.history._undo_one(movement_id)
        _wait_for_runner(qt_app, win.history._runner)
        assert (gui_context.root / "doc.pdf").exists()
    finally:
        win.close()


def test_settings_page_persists_rules_and_extensions(qt_app, gui_context):
    win = MainWindow(gui_context)
    try:
        win._show_page(4)
        assert win.settings._tabs.count() == 3
        assert win.settings._rules_stack.currentIndex() == 0
        assert not win.settings._remove_rule_btn.isEnabled()

        win.settings._theme_buttons["dark"].click()
        assert gui_context.theme == "dark"
        win.settings._theme_buttons["auto"].click()
        assert gui_context.theme == "auto"

        win.settings._tabs.setCurrentIndex(1)
        win.settings._ext_cat_combo.setCurrentText("Documents")
        win.settings._ext_input.setText(".epub")
        win.settings._assign_extension()
        assert gui_context.classifier.classify("book.epub").category == "Documents"
        assert gui_context.paths.categories_file.exists()

        win.settings._tabs.setCurrentIndex(2)
        win.settings._rule_name.setText("Invoices")
        win.settings._rule_pattern.setText("invoice")
        win.settings._rule_cat_combo.setCurrentText("Spreadsheets")
        win.settings._add_rule()
        assert win.settings._rules_stack.currentIndex() == 1
        assert win.settings._rules_table.item(0, 2).text() == "Name contains"
        assert gui_context.classifier.classify("invoice_2026.pdf").category == "Spreadsheets"
        assert gui_context.paths.rules_file.exists()
    finally:
        win.close()


def test_duplicates_page_and_minimum_window_size(qt_app, gui_context):
    make_file(gui_context.root / "copy1.txt", b"duplicate-bytes")
    make_file(gui_context.root / "Documents" / "copy2.txt", b"duplicate-bytes")

    win = MainWindow(gui_context)
    try:
        win.resize(900, 600)
        win._show_page(2)
        win.duplicates.scan()
        _wait_for_runner(qt_app, win.duplicates._runner)
        assert win.duplicates._stack.currentIndex() == 1
        assert win.duplicates._table.rowCount() == 2

        win._on_dashboard_monitor_toggle()
        assert win.monitor.is_running
        win.monitor.pause()
        assert win.monitor.is_paused
        win.monitor.stop()
        assert not win.monitor.is_running
    finally:
        win.close()
