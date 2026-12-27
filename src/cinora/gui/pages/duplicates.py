"""Redesigned DuplicatesPage matching AI Studio v2.1 grouped SHA-256 cards."""
from __future__ import annotations

import subprocess
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from cinora.context import AppContext
from cinora.gui.icons import get_category_pixmap, get_icon
from cinora.gui.theme import (
    SPACE_PAGE_X,
    SPACE_PAGE_Y,
    ThemePalette,
    get_category_color,
    get_palette,
)
from cinora.gui.widgets.badges import ToggleSwitch
from cinora.gui.widgets.card import Card
from cinora.gui.widgets.empty_state import EmptyState
from cinora.gui.widgets.loading import SmoothProgressBar
from cinora.services.duplicates import DuplicateReport
from cinora.utils.formatting import format_size
from cinora.workers.base import TaskRunner
from cinora.workers.duplicate_worker import DuplicateScanWorker


def _reveal_in_explorer(path: Path) -> None:
    if sys.platform == "win32" and path.exists():
        subprocess.Popen(["explorer", "/select,", str(path)])
        return
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))


def _format_modified(path: Path) -> str:
    try:
        dt = datetime.fromtimestamp(path.stat().st_mtime)
        return dt.strftime("%d %b %Y")
    except OSError:
        return "—"


class DuplicatesPage(QWidget):
    """Identify-only duplicate finder rendered as calm grouped SHA-256 cards."""

    toast_requested = Signal(str, str)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._palette: ThemePalette = get_palette("light")
        self._runner = TaskRunner(self)
        self._report: DuplicateReport | None = None
        self._group_cards: list[Card] = []
        self._duplicate_row_count = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(SPACE_PAGE_X, SPACE_PAGE_Y, SPACE_PAGE_X, SPACE_PAGE_Y)
        root.setSpacing(18)

        # Header
        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        title = QLabel("Duplicates")
        title.setObjectName("PageTitle")
        self._path_lbl = QLabel(str(ctx.root))
        self._path_lbl.setObjectName("MonoText")
        title_col.addWidget(title)
        title_col.addWidget(self._path_lbl)
        root.addLayout(title_col)

        # Unified Toolbar
        self._toolbar_card = Card(padding=(16, 14, 16, 14))
        row = QHBoxLayout()
        row.setSpacing(12)

        self._scan_btn = QPushButton("  Scan for Duplicates")
        self._scan_btn.setObjectName("PrimaryButton")
        self._scan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._scan_btn.clicked.connect(self.scan)

        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setObjectName("GhostDangerButton")
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.hide()
        self._cancel_btn.clicked.connect(self._runner.cancel)

        self._include_toggle = ToggleSwitch(True)
        inc_lbl = QLabel("Include category folders")
        inc_lbl.setStyleSheet("font-size: 13px;")

        self._safety_note = QLabel("Identify-only · Never deletes")

        row.addWidget(self._scan_btn)
        row.addWidget(self._cancel_btn)
        row.addSpacing(6)
        row.addWidget(self._include_toggle)
        row.addWidget(inc_lbl)
        row.addStretch(1)
        row.addWidget(self._safety_note)
        self._toolbar_card.content_layout().addLayout(row)

        self._progress_wrap = QWidget()
        pl = QVBoxLayout(self._progress_wrap)
        pl.setContentsMargins(0, 4, 0, 0)
        pl.setSpacing(6)
        ph = QHBoxLayout()
        self._stage_lbl = QLabel("Grouping files by size…")
        self._stage_lbl.setObjectName("MutedText")
        self._pct_lbl = QLabel("0%")
        self._pct_lbl.setObjectName("MonoText")
        ph.addWidget(self._stage_lbl)
        ph.addStretch(1)
        ph.addWidget(self._pct_lbl)
        self.progress_bar = SmoothProgressBar()
        pl.addLayout(ph)
        pl.addWidget(self.progress_bar)
        self._progress_wrap.hide()
        self._toolbar_card.content_layout().addWidget(self._progress_wrap)
        root.addWidget(self._toolbar_card)

        # EmptyState vs Grouped Results Stack (index 0 = empty, index 1 = results)
        self._empty_card = Card(padding=(0, 0, 0, 0))
        self.empty_state = EmptyState(
            "shield_check",
            "Find duplicate files safely",
            "Cinora groups files by exact byte size, pre-filters large files with head/tail hashing, and confirms matches using full SHA-256 checksums.",
            footnote="Review copies in Explorer at your own pace",
        )
        self._empty_card.content_layout().addWidget(self.empty_state)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._results_host = QWidget()
        self._results_layout = QVBoxLayout(self._results_host)
        self._results_layout.setContentsMargins(0, 0, 0, 12)
        self._results_layout.setSpacing(14)
        self._scroll.setWidget(self._results_host)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._empty_card)
        self._stack.addWidget(self._scroll)
        root.addWidget(self._stack, 1)

        self.apply_palette(self._palette)

    def apply_palette(self, p: ThemePalette) -> None:
        self._palette = p
        self._scan_btn.setIcon(get_icon("search", "#FFFFFF", size=14))
        self._safety_note.setStyleSheet(f"color: {p.success}; font-size: 12px; font-weight: 500;")
        self._toolbar_card.apply_palette(p)
        self._empty_card.apply_palette(p)
        self._include_toggle.apply_palette(p)
        self.progress_bar.apply_palette(p)
        self.empty_state.apply_palette(p)
        if self._report is not None and self._report.groups:
            self._populate(self._report)

    def set_theme(self, mode: str) -> None:
        self.apply_palette(get_palette(mode))

    def folder_changed(self) -> None:
        self._path_lbl.setText(str(self._ctx.root))
        self._report = None
        self._clear_results()
        self.empty_state.set_content(
            "Find duplicate files safely",
            "Cinora groups files by exact byte size, pre-filters large files with head/tail hashing, and confirms matches using full SHA-256 checksums.",
            "Review copies in Explorer at your own pace",
        )
        self._stack.setCurrentIndex(0)

    def _clear_results(self) -> None:
        self._group_cards.clear()
        self._duplicate_row_count = 0
        while self._results_layout.count():
            item = self._results_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

    @Slot()
    def scan(self) -> None:
        if self._runner.running:
            return
        self._progress_wrap.show()
        self.progress_bar.setIndeterminate(True)
        self._stage_lbl.setText("Grouping files by size…")
        self._pct_lbl.setText("…")
        self._scan_btn.setEnabled(False)
        self._cancel_btn.show()
        self._include_toggle.setEnabled(False)
        self._runner.start(
            DuplicateScanWorker(
                self._ctx.root,
                include_subfolders=self._include_toggle.isChecked(),
            ),
            self._on_scan_done,
            self._on_scan_error,
            self._on_progress,
        )

    @Slot(int, int, str)
    def _on_progress(self, current: int, total: int, message: str) -> None:
        pct = int(round((current / max(total, 1)) * 100))
        self.progress_bar.setValue(pct, animate=True)
        self._pct_lbl.setText(f"{pct}%")
        self._stage_lbl.setText(message)

    @Slot(object)
    def _on_scan_done(self, report: DuplicateReport) -> None:
        self._progress_wrap.hide()
        self.progress_bar.setIndeterminate(False)
        self._scan_btn.setEnabled(True)
        self._cancel_btn.hide()
        self._include_toggle.setEnabled(True)
        self._report = report
        self._populate(report)
        if report.cancelled:
            self.toast_requested.emit(
                f"Scan cancelled after checking {report.files_scanned} file(s).", "warning"
            )
        elif not report.groups:
            self.toast_requested.emit(
                f"No duplicates found across {report.files_scanned} file(s).", "success"
            )
        else:
            self.toast_requested.emit(f"Found {len(report.groups)} duplicate group(s).", "info")

    @Slot(str)
    def _on_scan_error(self, message: str) -> None:
        self._progress_wrap.hide()
        self.progress_bar.setIndeterminate(False)
        self._scan_btn.setEnabled(True)
        self._cancel_btn.hide()
        self._include_toggle.setEnabled(True)
        self.toast_requested.emit(message, "error")

    def _populate(self, report: DuplicateReport) -> None:
        p = self._palette
        self._clear_results()

        if not report.groups:
            self.empty_state.set_content(
                "No duplicate files found",
                f"Checked {report.files_scanned} file(s) with zero exact SHA-256 matches.",
                "Every file in this folder is unique",
            )
            self._stack.setCurrentIndex(0)
            return

        # Summary header strip
        summary = QWidget()
        sl = QHBoxLayout(summary)
        sl.setContentsMargins(2, 2, 2, 2)
        left_lbl = QLabel(
            f"<b>{len(report.groups)} duplicate group{'s' if len(report.groups) != 1 else ''}</b> "
            f"detected across {report.files_scanned:,} scanned files"
        )
        left_lbl.setStyleSheet(f"color: {p.text_secondary}; font-size: 13px;")
        right_lbl = QLabel(f"Reclaimable:  <b>{format_size(report.total_wasted_bytes)}</b>")
        right_lbl.setStyleSheet(
            f'font-family: "Cascadia Mono", "Consolas", monospace; color: {p.text_primary}; font-size: 12px;'
        )
        sl.addWidget(left_lbl)
        sl.addStretch(1)
        sl.addWidget(right_lbl)
        self._results_layout.addWidget(summary)

        for group in report.groups:
            card = Card(padding=(0, 0, 0, 0))
            card.apply_palette(p)
            self._group_cards.append(card)

            # Group header bar (scoped object name so child labels stay clean)
            head = QWidget()
            head.setObjectName("DupGroupHead")
            head.setStyleSheet(
                f"QWidget#DupGroupHead {{ background-color: {p.surface_subtle}; border-top-left-radius: 12px; "
                f"border-top-right-radius: 12px; border-bottom: 1px solid {p.border}; }}"
            )
            hl = QHBoxLayout(head)
            hl.setContentsMargins(18, 11, 18, 11)
            hl.setSpacing(10)

            cat_guess = self._ctx.classifier.classify(group.paths[0]).category
            cat_color = get_category_color(cat_guess, p.is_dark)
            ic = QLabel()
            ic.setFixedSize(16, 16)
            ic.setPixmap(get_category_pixmap(cat_guess, cat_color, size=15))

            grp_title = QLabel(f"{len(group.paths)} identical copies")
            grp_title.setStyleSheet(f"color: {p.text_primary}; font-size: 13px; font-weight: 600;")
            grp_size = QLabel(f"·  {format_size(group.size)} each")
            grp_size.setStyleSheet(
                f'font-family: "Cascadia Mono", "Consolas", monospace; color: {p.text_muted}; font-size: 12px;'
            )
            short_hash = f"SHA-256  {group.sha256[:8]}…{group.sha256[-4:]}"
            hash_lbl = QLabel(short_hash)
            hash_lbl.setToolTip(f"Full SHA-256: {group.sha256}")
            hash_lbl.setStyleSheet(
                f'font-family: "Cascadia Mono", "Consolas", monospace; color: {p.text_muted}; font-size: 11px;'
            )
            hl.addWidget(ic)
            hl.addWidget(grp_title)
            hl.addWidget(grp_size)
            hl.addStretch(1)
            hl.addWidget(hash_lbl)
            card.content_layout().addWidget(head)

            # Determine oldest file by mtime for calm label
            def _mtime(fp: Path) -> float:
                try:
                    return fp.stat().st_mtime
                except OSError:
                    return float("inf")

            ordered = sorted(group.paths, key=_mtime)
            for idx, path in enumerate(ordered):
                self._duplicate_row_count += 1
                row_w = QWidget()
                row_w.setStyleSheet(
                    f"border-top: {'none' if idx == 0 else f'1px solid {p.border_subtle}'};"
                )
                rl = QHBoxLayout(row_w)
                rl.setContentsMargins(18, 11, 18, 11)
                rl.setSpacing(12)

                col = QVBoxLayout()
                col.setSpacing(2)
                try:
                    rel_display = str(path.relative_to(report.root))
                except ValueError:
                    rel_display = str(path)
                top_line = QHBoxLayout()
                top_line.setSpacing(8)
                path_lbl = QLabel(rel_display)
                path_lbl.setToolTip(str(path))
                path_lbl.setStyleSheet(
                    f'font-family: "Cascadia Mono", "Consolas", monospace; color: {p.text_primary}; font-size: 12.5px; font-weight: 500;'
                )
                role_lbl = QLabel("Oldest copy" if idx == 0 else "Duplicate")
                role_lbl.setStyleSheet(f"color: {p.text_muted}; font-size: 11px;")
                top_line.addWidget(path_lbl)
                top_line.addWidget(role_lbl)
                top_line.addStretch(1)

                mod_lbl = QLabel(f"Modified {_format_modified(path)}")
                mod_lbl.setStyleSheet(f"color: {p.text_muted}; font-size: 11.5px;")
                col.addLayout(top_line)
                col.addWidget(mod_lbl)

                reveal_btn = QPushButton("  Reveal")
                reveal_btn.setObjectName("SecondaryButton")
                reveal_btn.setIcon(get_icon("folder", p.text_secondary, size=13))
                reveal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                reveal_btn.clicked.connect(lambda _c=False, fp=path: _reveal_in_explorer(fp))

                rl.addLayout(col, 1)
                rl.addWidget(reveal_btn, 0, Qt.AlignmentFlag.AlignVCenter)
                card.content_layout().addWidget(row_w)

            self._results_layout.addWidget(card)

        self._results_layout.addStretch(1)
        self._stack.setCurrentIndex(1)

    def shutdown(self) -> None:
        self.progress_bar.stop()
        self._runner.shutdown()
