"""Tests for v2.1.0 optimizations, AI Studio widgets, responsive sidebar, and CLI modes."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QLabel

from cinora.app import run as app_run
from cinora.config import APP_VERSION
from cinora.context import AppContext
from cinora.core.categories import CategoryRegistry
from cinora.core.classifier import Classifier
from cinora.core.rules import MatchType, SortRule
from cinora.core.validator import PARTIAL_PREFIX
from cinora.database.connection import open_database
from cinora.database.repositories import (
    MovementRepository,
    OperationMode,
    OperationRepository,
    SettingsRepository,
)
from cinora.gui.icons import AVAILABLE_ICONS, brand_logo_pixmap, get_icon, icon_pixmap
from cinora.gui.main_window import MainWindow
from cinora.gui.theme import SIDEBAR_COMPACT_W, SIDEBAR_EXPANDED_W, get_palette
from cinora.gui.widgets.animated_stack import AnimatedStackedWidget
from cinora.gui.widgets.badges import StatusLabel, ToastBanner, ToggleSwitch
from cinora.gui.widgets.card import Card
from cinora.gui.widgets.empty_state import EmptyState
from cinora.gui.widgets.loading import ShimmerSkeleton, SmoothProgressBar
from cinora.services.duplicates import find_duplicates
from cinora.services.history_manager import HistoryManager
from cinora.services.organizer import build_plan
from cinora.services.recovery import recover_incomplete
from cinora.utils.paths import AppPaths
from conftest import make_file


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


def test_category_registry_reverse_index_stays_consistent():
    reg = CategoryRegistry()
    assert reg.category_for_extension("pdf") == "Documents"
    assert reg.category_for_extension("UNKNOWNEXT") == "Others"

    reg.add_category("Design", ["fig", "psd"])
    assert reg.category_for_extension("FIG") == "Design"
    assert reg.category_for_extension("psd") == "Design"

    reg.assign_extension("Documents", "psd")
    assert reg.category_for_extension("psd") == "Documents"
    assert "psd" not in reg.extensions("Design")

    reg.rename_category("Design", "UI Design")
    assert reg.category_for_extension("fig") == "UI Design"

    reg.remove_extension("fig")
    assert reg.category_for_extension("fig") == "Others"

    reg.remove_category("UI Design")
    assert not reg.has_category("UI Design")


def test_batched_counts_for_operations_matches_single_queries(db):
    ops = OperationRepository(db)
    movs = MovementRepository(db)
    op1 = ops.create(OperationMode.MANUAL)
    op2 = ops.create(OperationMode.AUTOMATIC)
    op3 = ops.create(OperationMode.MANUAL)

    m1 = movs.add_pending(op1, "a.pdf", "Documents/a.pdf", 10)
    movs.mark_completed(m1, "Documents/a.pdf")
    m2 = movs.add_pending(op1, "b.pdf", "Documents/b.pdf", 12)
    movs.mark_failed(m2, "locked")
    m3 = movs.add_pending(op2, "c.png", "Images/c.png", 20)
    movs.mark_completed(m3, "Images/c.png")

    batched = movs.counts_for_operations([op1, op2, op3])
    assert batched[op1] == {"COMPLETED": 1, "FAILED": 1}
    assert batched[op2] == {"COMPLETED": 1}
    assert batched[op3] == {}
    assert movs.counts_for_operations([]) == {}

    sessions = HistoryManager(db).list_sessions(limit=10)
    assert len(sessions) == 3
    by_id = {s.operation.id: s.counts for s in sessions}
    assert by_id[op1] == batched[op1]
    assert by_id[op2] == batched[op2]
    assert by_id[op3] == {}


def test_find_duplicates_partial_prehash_for_large_files(tmp_path):
    root = tmp_path / "dl"
    size = 300 * 1024
    prefix = b"A" * (100 * 1024)
    suffix = b"Z" * (100 * 1024)

    mid_diff_1 = b"1" * (size - len(prefix) - len(suffix))
    mid_diff_2 = b"2" * (size - len(prefix) - len(suffix))
    make_file(root / "same_edges_1.bin", prefix + mid_diff_1 + suffix)
    make_file(root / "same_edges_2.bin", prefix + mid_diff_2 + suffix)
    make_file(root / "diff_tail.bin", prefix + mid_diff_1 + (b"Y" * len(suffix)))

    dup_payload = prefix + (b"M" * len(mid_diff_1)) + suffix
    d1 = make_file(root / "real_dup_1.bin", dup_payload)
    d2 = make_file(root / "Archives" / "real_dup_2.bin", dup_payload)

    report = find_duplicates(root, include_subfolders=True)
    assert len(report.groups) == 1
    assert set(report.groups[0].paths) == {d1, d2}


def test_build_plan_caches_existing_names_and_handles_collisions(tmp_path, classifier):
    root = tmp_path / "dl"
    make_file(root / "Documents" / "report.pdf", b"existing")
    make_file(root / "report.pdf", b"incoming")
    make_file(root / "notes.txt", b"text")

    plan = build_plan(root, classifier)
    by_name = {i.source.name: i for i in plan.items}
    assert by_name["report.pdf"].destination.name == "report (1).pdf"
    assert by_name["notes.txt"].destination.name == "notes.txt"


def test_recovery_deduplicates_leftover_partials_per_folder(db, tmp_path):
    doc_dir = tmp_path / "Documents"
    partial = make_file(doc_dir / f"{PARTIAL_PREFIX}abc", b"12")
    s1 = make_file(tmp_path / "a.pdf", b"aaa")
    s2 = make_file(tmp_path / "b.pdf", b"bbb")
    op = OperationRepository(db).create(OperationMode.MANUAL)
    repo = MovementRepository(db)
    repo.add_pending(op, s1, doc_dir / "a.pdf", 3)
    repo.add_pending(op, s2, doc_dir / "b.pdf", 3)

    report = recover_incomplete(db)
    assert report.leftover_partials == [partial]


def test_all_svg_icons_and_brand_logo_render_cleanly(qt_app):
    assert len(AVAILABLE_ICONS) >= 25
    for name in sorted(AVAILABLE_ICONS):
        assert not icon_pixmap(name, "#3B66D4", size=18).isNull(), name
        assert not get_icon(name, "#111827", size=16).isNull(), name
    assert not brand_logo_pixmap(36).isNull()


def test_v21_widgets_lifecycle(qt_app):
    card = Card()
    card.apply_palette(get_palette("dark"))

    empty = EmptyState(
        "scan",
        "Find duplicate files safely",
        "Cinora groups files by exact byte size, pre-filters large files with head/tail hashing, and confirms matches using full SHA-256 checksums.",
        footnote="Review copies in Explorer at your own pace",
    )
    empty.resize(900, 500)
    empty.apply_palette(get_palette("light"))
    assert empty.minimumHeight() >= 250
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QFontMetrics
    desc_fm = QFontMetrics(empty._desc.font())
    needed_desc = desc_fm.boundingRect(
        QRect(0, 0, empty._desc.width(), 4000), Qt.TextFlag.TextWordWrap, empty._desc.text()
    ).height()
    assert empty._desc.height() >= needed_desc
    foot_fm = QFontMetrics(empty._footnote.font())
    needed_foot = foot_fm.boundingRect(
        QRect(0, 0, empty._footnote.width(), 4000), Qt.TextFlag.TextWordWrap, empty._footnote.text()
    ).height()
    assert empty._footnote.height() >= needed_foot

    stack = AnimatedStackedWidget()
    stack.addWidget(QLabel("One"))
    stack.addWidget(QLabel("Two"))
    stack.setCurrentIndex(1)
    assert stack.currentIndex() == 1
    stack.stop_transition()

    skel = ShimmerSkeleton(height=16)
    skel.apply_palette(get_palette("dark"))
    skel.stop()

    bar = SmoothProgressBar()
    bar.setValue(45, animate=False)
    assert bar.value() == 45
    bar.setIndeterminate(True)
    assert bar.is_indeterminate()
    bar.stop()

    status = StatusLabel("Completed", "success")
    status.set_status("Undone", "neutral")
    status.apply_palette(get_palette("dark"))

    toggle = ToggleSwitch(False)
    assert not toggle.isChecked()
    toggle.setChecked(True, animate=False)
    assert toggle.isChecked()

    toast = ToastBanner()
    toast.show_message("Saved", tone="success", duration_ms=0)
    assert toast.isVisible()
    toast.stop()


def test_organiser_filter_segments_rule_reorder_and_responsive_sidebar(qt_app, tmp_path):
    paths = AppPaths(tmp_path / "appdata")
    paths.ensure()
    root = tmp_path / "downloads"
    root.mkdir()
    make_file(root / "invoice_alpha.pdf", b"a")
    make_file(root / "photo_beta.jpg", b"b")
    opened = open_database(paths.db_file, paths.backups_dir)
    try:
        ctx = AppContext(
            paths=paths,
            conn=opened.conn,
            settings=SettingsRepository(opened.conn),
            history=HistoryManager(opened.conn),
            classifier=Classifier(CategoryRegistry()),
            root=root,
            theme="light",
        )
        win = MainWindow(ctx)
        try:
            # Responsive sidebar rail collapse below 980px
            win.resize(1200, 720)
            win.show()
            qt_app.processEvents()
            assert win._sidebar.width() == SIDEBAR_EXPANDED_W
            win.resize(860, 620)
            qt_app.processEvents()
            assert win._sidebar.width() == SIDEBAR_COMPACT_W

            # Organiser filter + segmented counts
            plan = build_plan(root, ctx.classifier)
            win.organiser._plan = plan
            win.organiser._populate_table(plan)
            assert "All 2" in win.organiser._seg_buttons["all"].text()
            win.organiser._filter_edit.setText("invoice")
            assert not win.organiser._table.isRowHidden(0)
            assert win.organiser._table.isRowHidden(1)
            win.organiser._filter_edit.clear()
            assert not win.organiser._table.isRowHidden(1)

            # Per-row rule priority reorder
            win.settings._ctx.rules.extend(
                [
                    SortRule("First", MatchType.NAME_CONTAINS, "inv", "Documents"),
                    SortRule("Second", MatchType.NAME_CONTAINS, "pho", "Images"),
                ]
            )
            win.settings._populate_rules()
            win.settings._move_rule(1, -1)
            assert [r.name for r in ctx.rules] == ["Second", "First"]
        finally:
            win.close()
    finally:
        opened.conn.close()


def test_app_cli_version_and_smoke_test(capsys):
    assert app_run(["--version"]) == 0
    captured = capsys.readouterr()
    assert APP_VERSION in captured.out

    assert app_run(["--smoke-test"]) == 0
    captured = capsys.readouterr()
    assert "smoke test OK" in captured.out
