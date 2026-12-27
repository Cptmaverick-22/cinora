"""Redesigned SettingsPage — AI Studio v2.1 tabs, per-row rule controls & Software Updates."""
from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from cinora.config import APP_NAME, APP_TAGLINE, APP_VERSION
from cinora.context import AppContext
from cinora.core.categories import CategoryRegistry
from cinora.core.rules import MatchType, SortRule
from cinora.gui.icons import get_category_icon, get_icon, render_brand_logo
from cinora.gui.theme import SPACE_PAGE_X, SPACE_PAGE_Y, ThemePalette, get_category_color, get_palette
from cinora.gui.widgets.badges import StatusLabel, ToggleSwitch
from cinora.gui.widgets.card import Card
from cinora.gui.widgets.empty_state import EmptyState
from cinora.gui.widgets.loading import SmoothProgressBar
from cinora.services.config_store import save_registry, save_rules
from cinora.services.updater import (
    SETTING_CHECK_ON_STARTUP,
    SETTING_LAST_CHECKED,
    UpdateCheckResult,
    UpdateStatus,
    load_local_build_info,
)
from cinora.utils.formatting import format_local_time, format_size
from cinora.utils.windows import is_startup_enabled, set_startup_enabled

log = logging.getLogger(__name__)

_MATCH_LABELS = {
    MatchType.NAME_CONTAINS: "Name contains",
    MatchType.EXTENSION: "Extension",
    MatchType.GLOB: "Glob pattern",
}


def _open_path(path: Path) -> None:
    if sys.platform == "win32" and path.exists():
        if path.is_file():
            subprocess.Popen(["explorer", "/select,", str(path)])
        else:
            subprocess.Popen(["explorer", str(path)])
        return
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path if path.is_dir() else path.parent)))


class SettingsPage(QWidget):
    """Configures workspace, appearance, safety, updates, categories & custom rules."""

    folder_changed = Signal()
    theme_changed = Signal(str)
    classifier_changed = Signal()
    monitoring_changed = Signal(bool)
    check_updates_requested = Signal()
    download_update_requested = Signal()
    cancel_update_requested = Signal()
    view_release_notes_requested = Signal()
    toast_requested = Signal(str, str)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._palette: ThemePalette = get_palette("light")
        self._building_rules = False
        self._cards: list[Card] = []
        self._toggles: list[ToggleSwitch] = []
        self._build_info = load_local_build_info()

        root = QVBoxLayout(self)
        root.setContentsMargins(SPACE_PAGE_X, SPACE_PAGE_Y, SPACE_PAGE_X, SPACE_PAGE_Y)
        root.setSpacing(14)

        title = QLabel("Settings")
        title.setObjectName("PageTitle")
        sub = QLabel("Configure your default folder, appearance, updates, categories, and custom sorting rules.")
        sub.setObjectName("PageSubtitle")
        root.addWidget(title)
        root.addWidget(sub)

        self._tabs = QTabWidget()
        self._tabs.tabBar().setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._tabs.addTab(self._build_general_tab(), "General && Safety")
        self._tabs.addTab(self._build_categories_tab(), "Categories && Extensions")
        self._tabs.addTab(self._build_rules_tab(), "Custom Rules")
        root.addWidget(self._tabs, 1)

        self.apply_palette(self._palette)
        self.refresh()

    def _build_general_tab(self) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 4, 8, 16)
        layout.setSpacing(14)

        # Workspace & Appearance
        ws_card = Card(padding=(22, 18, 22, 18))
        ws_title = QLabel("Workspace & Appearance")
        ws_title.setObjectName("CardTitle")
        ws_card.content_layout().addWidget(ws_title)

        folder_row = QHBoxLayout()
        folder_row.setSpacing(10)
        folder_lbl = QLabel("Default folder")
        folder_lbl.setFixedWidth(130)
        folder_lbl.setObjectName("MutedText")
        self._folder_edit = QLineEdit(str(self._ctx.root))
        self._folder_edit.setReadOnly(True)
        self._browse_btn = QPushButton("  Browse")
        self._browse_btn.setObjectName("SecondaryButton")
        self._browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._browse_btn.clicked.connect(self._browse_folder)
        folder_row.addWidget(folder_lbl)
        folder_row.addWidget(self._folder_edit, 1)
        folder_row.addWidget(self._browse_btn)
        ws_card.content_layout().addLayout(folder_row)

        theme_row = QHBoxLayout()
        theme_row.setSpacing(10)
        theme_lbl = QLabel("Appearance")
        theme_lbl.setFixedWidth(130)
        theme_lbl.setObjectName("MutedText")
        seg_frame = QFrame()
        seg_frame.setObjectName("SegmentGroup")
        seg_layout = QHBoxLayout(seg_frame)
        seg_layout.setContentsMargins(2, 2, 2, 2)
        seg_layout.setSpacing(2)
        self._theme_group = QButtonGroup(self)
        self._theme_group.setExclusive(True)
        self._theme_buttons: dict[str, QPushButton] = {}
        for mode, label in (("auto", "Auto (System)"), ("light", "Light"), ("dark", "Dark")):
            b = QPushButton(label)
            b.setObjectName("SegmentButton")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, m=mode: self._on_theme_selected(m))
            self._theme_group.addButton(b)
            self._theme_buttons[mode] = b
            seg_layout.addWidget(b)
        theme_row.addWidget(theme_lbl)
        theme_row.addWidget(seg_frame)
        theme_row.addStretch(1)
        ws_card.content_layout().addLayout(theme_row)
        layout.addWidget(ws_card)
        self._cards.append(ws_card)

        # File Safety
        safe_card = Card(padding=(22, 18, 22, 18))
        safe_title = QLabel("File Safety")
        safe_title.setObjectName("CardTitle")
        safe_card.content_layout().addWidget(safe_title)
        safe_row = QHBoxLayout()
        safe_text = QVBoxLayout()
        safe_text.setSpacing(3)
        safe_main = QLabel("Verify SHA-256 checksum on cross-drive copies")
        safe_main.setWordWrap(True)
        safe_main.setStyleSheet("font-size: 13px; font-weight: 500;")
        safe_desc = QLabel(
            "Cinora never overwrites existing files, never follows links or junctions, and journals every move in SQLite before touching disk."
        )
        safe_desc.setObjectName("MutedText")
        safe_desc.setWordWrap(True)
        safe_text.addWidget(safe_main)
        safe_text.addWidget(safe_desc)
        self._verify_hash_chk = ToggleSwitch(True)
        self._verify_hash_chk.toggled.connect(self._on_verify_hash_toggled)
        safe_row.addLayout(safe_text, 1)
        safe_row.addWidget(self._verify_hash_chk)
        safe_card.content_layout().addLayout(safe_row)
        layout.addWidget(safe_card)
        self._cards.append(safe_card)
        self._toggles.append(self._verify_hash_chk)

        # Automation & Startup
        auto_card = Card(padding=(22, 18, 22, 18))
        auto_title = QLabel("Automation & Startup")
        auto_title.setObjectName("CardTitle")
        auto_card.content_layout().addWidget(auto_title)
        self._auto_monitor_chk = ToggleSwitch(False)
        self._auto_monitor_chk.toggled.connect(self._on_auto_monitor_toggled)
        self._startup_chk = ToggleSwitch(False)
        self._startup_chk.toggled.connect(self._on_startup_toggled)
        auto_card.content_layout().addLayout(
            self._switch_row("Automatically organise newly downloaded files", self._auto_monitor_chk)
        )
        auto_card.content_layout().addLayout(
            self._switch_row("Start Cinora automatically when Windows signs in", self._startup_chk)
        )
        layout.addWidget(auto_card)
        self._cards.append(auto_card)
        self._toggles.extend([self._auto_monitor_chk, self._startup_chk])

        # Software Updates Card
        upd_card = Card(padding=(22, 18, 22, 18))
        upd_head = QHBoxLayout()
        upd_title = QLabel("Software Updates")
        upd_title.setObjectName("CardTitle")
        self._update_status = StatusLabel("Not checked yet", "neutral")
        upd_head.addWidget(upd_title)
        upd_head.addStretch(1)
        upd_head.addWidget(self._update_status)
        upd_card.content_layout().addLayout(upd_head)

        commit_note = f" · build {self._build_info.commit_sha[:7]}" if self._build_info.commit_sha else ""
        self._update_detail = QLabel(
            f"Installed: v{APP_VERSION}{commit_note}. Detects newer versions and modified assets on the same release version."
        )
        self._update_detail.setObjectName("MutedText")
        self._update_detail.setWordWrap(True)
        upd_card.content_layout().addWidget(self._update_detail)

        self._check_startup_chk = ToggleSwitch(False)
        self._check_startup_chk.toggled.connect(self._on_check_updates_startup_toggled)
        upd_card.content_layout().addLayout(
            self._switch_row("Check for updates on startup (off keeps Cinora 100% offline)", self._check_startup_chk)
        )

        # Download progress (hidden unless downloading)
        self._upd_progress_wrap = QWidget()
        upl = QVBoxLayout(self._upd_progress_wrap)
        upl.setContentsMargins(0, 4, 0, 0)
        upl.setSpacing(6)
        uph = QHBoxLayout()
        self._upd_progress_lbl = QLabel("Downloading update…")
        self._upd_progress_lbl.setObjectName("MutedText")
        self._upd_progress_pct = QLabel("0%")
        self._upd_progress_pct.setObjectName("MonoText")
        uph.addWidget(self._upd_progress_lbl)
        uph.addStretch(1)
        uph.addWidget(self._upd_progress_pct)
        self._upd_progress_bar = SmoothProgressBar()
        upl.addLayout(uph)
        upl.addWidget(self._upd_progress_bar)
        self._upd_progress_wrap.hide()
        upd_card.content_layout().addWidget(self._upd_progress_wrap)

        upd_btns = QHBoxLayout()
        upd_btns.setSpacing(8)
        self._check_upd_btn = QPushButton("  Check for Updates")
        self._check_upd_btn.setObjectName("SecondaryButton")
        self._check_upd_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._check_upd_btn.clicked.connect(self.check_updates_requested.emit)
        self._download_upd_btn = QPushButton("  Download & Install")
        self._download_upd_btn.setObjectName("PrimaryButton")
        self._download_upd_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._download_upd_btn.hide()
        self._download_upd_btn.clicked.connect(self.download_update_requested.emit)
        self._cancel_upd_btn = QPushButton("Cancel")
        self._cancel_upd_btn.setObjectName("GhostDangerButton")
        self._cancel_upd_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_upd_btn.hide()
        self._cancel_upd_btn.clicked.connect(self.cancel_update_requested.emit)
        self._notes_btn = QPushButton("Release Notes")
        self._notes_btn.setObjectName("GhostButton")
        self._notes_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._notes_btn.hide()
        self._notes_btn.clicked.connect(self.view_release_notes_requested.emit)
        upd_btns.addWidget(self._check_upd_btn)
        upd_btns.addWidget(self._download_upd_btn)
        upd_btns.addWidget(self._cancel_upd_btn)
        upd_btns.addWidget(self._notes_btn)
        upd_btns.addStretch(1)
        upd_card.content_layout().addLayout(upd_btns)

        layout.addWidget(upd_card)
        self._cards.append(upd_card)
        self._toggles.append(self._check_startup_chk)

        # About row
        about_card = Card(padding=(22, 16, 22, 16))
        ar = QHBoxLayout()
        ar.setSpacing(12)
        logo = QLabel()
        logo.setFixedSize(36, 36)
        logo.setPixmap(render_brand_logo(36))
        acol = QVBoxLayout()
        acol.setSpacing(2)
        at = QLabel(f"{APP_NAME} v{APP_VERSION}")
        at.setStyleSheet("font-size: 14px; font-weight: 600;")
        asub = QLabel(f"{APP_TAGLINE} · Local data in {self._ctx.paths.base}")
        asub.setObjectName("MutedText")
        asub.setWordWrap(True)
        acol.addWidget(at)
        acol.addWidget(asub)
        data_btn = QPushButton("Data Folder")
        data_btn.setObjectName("SecondaryButton")
        data_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        data_btn.clicked.connect(lambda: _open_path(self._ctx.paths.base))
        log_btn = QPushButton("View Log")
        log_btn.setObjectName("SecondaryButton")
        log_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        log_btn.clicked.connect(lambda: _open_path(self._ctx.paths.log_file))
        ar.addWidget(logo)
        ar.addLayout(acol, 1)
        ar.addWidget(data_btn)
        ar.addWidget(log_btn)
        about_card.content_layout().addLayout(ar)
        layout.addWidget(about_card)
        self._cards.append(about_card)

        layout.addStretch(1)
        scroll.setWidget(host)
        return scroll

    def _build_categories_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)

        card = Card(padding=(0, 0, 0, 0))
        head = QHBoxLayout()
        head.setContentsMargins(20, 16, 20, 12)
        title = QLabel("Category folders & extensions")
        title.setObjectName("CardTitle")
        self._new_cat_btn = QPushButton("  New Category")
        self._new_cat_btn.setObjectName("PrimaryButton")
        self._new_cat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._new_cat_btn.clicked.connect(self._add_category_inline)
        reset_btn = QPushButton("Reset Defaults")
        reset_btn.setObjectName("SecondaryButton")
        reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_btn.clicked.connect(self._reset_categories)
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self._new_cat_btn)
        head.addWidget(reset_btn)
        card.content_layout().addLayout(head)

        self._cat_table = QTableWidget(0, 2)
        self._cat_table.setHorizontalHeaderLabels(["Category", "Extensions"])
        self._cat_table.verticalHeader().setVisible(False)
        self._cat_table.verticalHeader().setDefaultSectionSize(40)
        self._cat_table.setShowGrid(False)
        self._cat_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._cat_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._cat_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        hdr = self._cat_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._cat_table.setColumnWidth(0, 210)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        card.content_layout().addWidget(self._cat_table, 1)

        bar = QHBoxLayout()
        bar.setContentsMargins(20, 12, 20, 14)
        bar.setSpacing(10)
        self._ext_cat_combo = QComboBox()
        self._ext_cat_combo.setMinimumWidth(175)
        self._ext_input = QLineEdit()
        self._ext_input.setPlaceholderText("Add or unassign extension (e.g. webp, iso)")
        assign_btn = QPushButton("Assign")
        assign_btn.setObjectName("PrimaryButton")
        assign_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        assign_btn.clicked.connect(self._assign_extension)
        unassign_btn = QPushButton("Unassign")
        unassign_btn.setObjectName("SecondaryButton")
        unassign_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        unassign_btn.clicked.connect(self._remove_extension)
        bar.addWidget(self._ext_cat_combo)
        bar.addWidget(self._ext_input, 1)
        bar.addWidget(assign_btn)
        bar.addWidget(unassign_btn)
        card.content_layout().addLayout(bar)

        layout.addWidget(card, 1)
        self._cards.append(card)
        return page

    def _build_rules_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)

        card = Card(padding=(0, 0, 0, 0))
        head = QVBoxLayout()
        head.setContentsMargins(20, 16, 20, 12)
        head.setSpacing(2)
        title = QLabel("Custom sorting rules")
        title.setObjectName("CardTitle")
        sub = QLabel("Rules run top-to-bottom before default extension mappings.")
        sub.setObjectName("MutedText")
        head.addWidget(title)
        head.addWidget(sub)
        card.content_layout().addLayout(head)

        self._rules_empty = EmptyState(
            "sliders",
            "No custom rules yet",
            "Route files by filename text, extension, or glob pattern using the builder below.",
            compact=True,
        )

        self._rules_table = QTableWidget(0, 6)
        self._rules_table.setHorizontalHeaderLabels(
            ["On", "Rule name", "Match", "Pattern", "Destination", "Order"]
        )
        self._rules_table.verticalHeader().setVisible(False)
        self._rules_table.verticalHeader().setDefaultSectionSize(44)
        self._rules_table.setShowGrid(False)
        self._rules_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._rules_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._rules_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        rh = self._rules_table.horizontalHeader()
        rh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._rules_table.setColumnWidth(0, 60)
        rh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        rh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        rh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        rh.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        rh.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self._rules_table.setColumnWidth(5, 114)

        self._rules_stack = QStackedWidget()
        self._rules_stack.addWidget(self._rules_empty)
        self._rules_stack.addWidget(self._rules_table)
        card.content_layout().addWidget(self._rules_stack, 1)

        # Clean single-row builder bar (priority arrows & delete live per row!)
        bar = QHBoxLayout()
        bar.setContentsMargins(20, 12, 20, 14)
        bar.setSpacing(8)
        self._rule_name = QLineEdit()
        self._rule_name.setPlaceholderText("Rule name (e.g. Invoices)")
        self._rule_type = QComboBox()
        self._rule_type.addItem("Name contains", MatchType.NAME_CONTAINS)
        self._rule_type.addItem("Extension", MatchType.EXTENSION)
        self._rule_type.addItem("Glob pattern", MatchType.GLOB)
        self._rule_pattern = QLineEdit()
        self._rule_pattern.setPlaceholderText("Pattern (e.g. invoice, *.bak)")
        self._rule_cat_combo = QComboBox()
        self._rule_cat_combo.setMinimumWidth(145)
        add_btn = QPushButton("Add Rule")
        add_btn.setObjectName("PrimaryButton")
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.clicked.connect(self._add_rule)
        bar.addWidget(self._rule_name, 1)
        bar.addWidget(self._rule_type)
        bar.addWidget(self._rule_pattern, 1)
        bar.addWidget(self._rule_cat_combo)
        bar.addWidget(add_btn)
        card.content_layout().addLayout(bar)

        layout.addWidget(card, 1)
        self._cards.append(card)
        return page

    def _switch_row(self, text: str, toggle: ToggleSwitch) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(12)
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("font-size: 13px; font-weight: 500;")
        row.addWidget(lbl, 1)
        row.addWidget(toggle)
        return row

    def apply_palette(self, p: ThemePalette) -> None:
        self._palette = p
        self._browse_btn.setIcon(get_icon("folder", p.text_secondary, size=14))
        self._new_cat_btn.setIcon(get_icon("plus", "#FFFFFF", size=14))
        self._check_upd_btn.setIcon(get_icon("refresh", p.text_secondary, size=14))
        self._download_upd_btn.setIcon(get_icon("download", "#FFFFFF", size=14))
        for card in self._cards:
            card.apply_palette(p)
        for toggle in self._toggles:
            toggle.apply_palette(p)
        self._upd_progress_bar.apply_palette(p)
        self._update_status.apply_palette(p)
        self._rules_empty.apply_palette(p)
        self._populate_categories()
        self._populate_rules()

    def set_theme(self, mode: str) -> None:
        self.apply_palette(get_palette(mode))

    # --- Update UI hooks ---
    def set_update_checking(self, checking: bool) -> None:
        self._check_upd_btn.setEnabled(not checking)
        if checking:
            self._update_status.set_status("Checking…", "neutral")
            self._update_detail.setText("Checking GitHub Releases for updates and modified assets…")

    def set_update_result(self, result: UpdateCheckResult) -> None:
        self._check_upd_btn.setEnabled(True)
        last = self._ctx.settings.get(SETTING_LAST_CHECKED)
        checked_note = f" · Last checked {format_local_time(last)}" if last else ""
        if result.status is UpdateStatus.UPDATE_AVAILABLE:
            self._update_status.set_status(f"v{result.latest.version} available", "accent")
            size_txt = format_size(result.latest.asset_size) if result.latest else ""
            self._update_detail.setText(f"{result.reason} Installer size: {size_txt}.{checked_note}")
            self._download_upd_btn.setText(f"  Download & Install v{result.latest.version}")
            self._download_upd_btn.show()
            self._notes_btn.show()
        elif result.status is UpdateStatus.ASSET_UPDATED:
            self._update_status.set_status("Updated asset available", "warning")
            size_txt = format_size(result.latest.asset_size) if result.latest else ""
            self._update_detail.setText(f"{result.reason} Installer size: {size_txt}.{checked_note}")
            self._download_upd_btn.setText("  Download Updated Build")
            self._download_upd_btn.show()
            self._notes_btn.show()
        else:
            self._update_status.set_status("Up to date", "success")
            self._update_detail.setText(f"{result.reason}{checked_note}")
            self._download_upd_btn.hide()
            self._notes_btn.setVisible(result.latest is not None)

    def set_update_error(self, message: str) -> None:
        self._check_upd_btn.setEnabled(True)
        self._update_status.set_status("Check failed", "warning")
        self._update_detail.setText(message)

    def set_update_downloading(self, active: bool, progress: int = 0, label: str = "") -> None:
        self._upd_progress_wrap.setVisible(active)
        self._cancel_upd_btn.setVisible(active)
        self._check_upd_btn.setEnabled(not active)
        self._download_upd_btn.setEnabled(not active)
        if active:
            self._upd_progress_bar.setValue(progress, animate=True)
            self._upd_progress_pct.setText(f"{progress}%")
            if label:
                self._upd_progress_lbl.setText(label)

    # --- Settings refresh & handlers ---
    def refresh(self) -> None:
        self._folder_edit.setText(str(self._ctx.root))
        self._folder_edit.setCursorPosition(0)
        for mode, btn in self._theme_buttons.items():
            btn.setChecked(mode == self._ctx.theme)
        self._verify_hash_chk.blockSignals(True)
        self._verify_hash_chk.setChecked(self._ctx.verify_hash, animate=False)
        self._verify_hash_chk.blockSignals(False)
        self._auto_monitor_chk.blockSignals(True)
        self._auto_monitor_chk.setChecked(self._ctx.auto_monitor, animate=False)
        self._auto_monitor_chk.blockSignals(False)
        self._startup_chk.blockSignals(True)
        self._startup_chk.setChecked(is_startup_enabled(), animate=False)
        self._startup_chk.blockSignals(False)
        check_on_start = self._ctx.settings.get(SETTING_CHECK_ON_STARTUP, "false").lower() == "true"
        self._check_startup_chk.blockSignals(True)
        self._check_startup_chk.setChecked(check_on_start, animate=False)
        self._check_startup_chk.blockSignals(False)
        self._populate_categories()
        self._populate_rules()

    def _browse_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Choose Default Folder", str(self._ctx.root)
        )
        if not chosen:
            return
        self._ctx.root = Path(chosen)
        self._folder_edit.setText(chosen)
        self._folder_edit.setCursorPosition(0)
        try:
            self._ctx.settings.set("downloads_dir", chosen)
        except Exception:  # noqa: BLE001
            log.exception("Could not save downloads_dir")
        self.folder_changed.emit()
        self.toast_requested.emit(f"Default folder updated to {chosen}.", "success")

    def _on_theme_selected(self, theme: str) -> None:
        for k, b in self._theme_buttons.items():
            b.setChecked(k == theme)
        if theme != self._ctx.theme:
            self.theme_changed.emit(theme)

    def _on_verify_hash_toggled(self, checked: bool) -> None:
        self._ctx.verify_hash = checked
        try:
            self._ctx.settings.set("verify_hash", "true" if checked else "false")
        except Exception:  # noqa: BLE001
            log.exception("Could not save verify_hash setting")

    def _on_auto_monitor_toggled(self, checked: bool) -> None:
        self._ctx.auto_monitor = checked
        try:
            self._ctx.settings.set("auto_monitor", "true" if checked else "false")
        except Exception:  # noqa: BLE001
            log.exception("Could not save auto_monitor setting")
        self.monitoring_changed.emit(checked)

    def _on_startup_toggled(self, checked: bool) -> None:
        try:
            set_startup_enabled(checked)
        except OSError as exc:
            log.exception("Could not update Windows startup setting")
            self._startup_chk.blockSignals(True)
            self._startup_chk.setChecked(not checked, animate=False)
            self._startup_chk.blockSignals(False)
            self.toast_requested.emit(f"Could not update Windows startup setting: {exc}", "error")

    def _on_check_updates_startup_toggled(self, checked: bool) -> None:
        try:
            self._ctx.settings.set(SETTING_CHECK_ON_STARTUP, "true" if checked else "false")
        except Exception:  # noqa: BLE001
            log.exception("Could not save check_updates_on_startup setting")

    def _populate_categories(self) -> None:
        p = self._palette
        names = self._ctx.registry.names
        self._cat_table.setUpdatesEnabled(False)
        try:
            self._cat_table.setRowCount(len(names))
            for row, name in enumerate(names):
                cat_item = QTableWidgetItem(name)
                cat_item.setIcon(get_category_icon(name, get_category_color(name, p.is_dark), size=15))
                exts = ", ".join(sorted(self._ctx.registry.extensions(name))) or "—"
                ext_item = QTableWidgetItem(exts)
                ext_item.setForeground(QColor(p.text_secondary))
                self._cat_table.setItem(row, 0, cat_item)
                self._cat_table.setItem(row, 1, ext_item)
        finally:
            self._cat_table.setUpdatesEnabled(True)

        for combo in (self._ext_cat_combo, self._rule_cat_combo):
            prev = combo.currentText()
            combo.clear()
            combo.addItems(names)
            if prev and prev in names:
                combo.setCurrentText(prev)

    def _assign_extension(self) -> None:
        category = self._ext_cat_combo.currentText()
        ext = self._ext_input.text().strip()
        if not category or not ext:
            return
        try:
            self._ctx.registry.assign_extension(category, ext)
            self._save_and_reload()
            self._ext_input.clear()
            self._populate_categories()
            self.toast_requested.emit(f"Assigned '.{ext.lstrip('.').lower()}' to {category}.", "success")
        except (ValueError, KeyError) as exc:
            self.toast_requested.emit(str(exc), "warning")

    def _remove_extension(self) -> None:
        ext = self._ext_input.text().strip()
        if not ext:
            return
        self._ctx.registry.remove_extension(ext)
        self._save_and_reload()
        self._ext_input.clear()
        self._populate_categories()
        self.toast_requested.emit(
            f"Unassigned '.{ext.lstrip('.').lower()}'. It falls back to Others.", "info"
        )

    def _add_category_inline(self) -> None:
        name, ok = QInputDialog.getText(self, "New Category", "Category folder name:")
        if not ok or not name.strip():
            return
        try:
            self._ctx.registry.add_category(name)
            self._save_and_reload()
            self._populate_categories()
            self.toast_requested.emit(f"Added category '{name.strip()}'.", "success")
        except ValueError as exc:
            self.toast_requested.emit(str(exc), "warning")

    def _reset_categories(self) -> None:
        answer = QMessageBox.question(
            self,
            "Reset Categories",
            "Restore default categories and extensions? Custom rules targeting removed categories will be dropped.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        fresh = CategoryRegistry()
        kept_rules = [r for r in self._ctx.rules if fresh.has_category(r.category)]
        self._ctx.reload_classifier(fresh, kept_rules)
        save_registry(self._ctx.paths.categories_file, self._ctx.registry)
        save_rules(self._ctx.paths.rules_file, self._ctx.rules)
        self._populate_categories()
        self._populate_rules()
        self.classifier_changed.emit()
        self.toast_requested.emit("Categories restored to defaults.", "info")

    def _populate_rules(self) -> None:
        p = self._palette
        self._building_rules = True
        self._rules_table.setUpdatesEnabled(False)
        try:
            rules = self._ctx.rules
            self._rules_table.setRowCount(len(rules))
            for row, rule in enumerate(rules):
                sw = ToggleSwitch(rule.enabled)
                sw.apply_palette(p)
                sw.toggled.connect(lambda checked, r=row: self._set_rule_enabled(r, checked))
                sw_holder = QWidget()
                sw_holder.setStyleSheet("background: transparent;")
                sl = QHBoxLayout(sw_holder)
                sl.setContentsMargins(10, 0, 4, 0)
                sl.addWidget(sw, 0, Qt.AlignmentFlag.AlignCenter)
                self._rules_table.setCellWidget(row, 0, sw_holder)
                self._rules_table.setItem(row, 0, QTableWidgetItem(""))

                self._rules_table.setItem(row, 1, QTableWidgetItem(rule.name))
                match_label = _MATCH_LABELS.get(MatchType(rule.match_type), str(rule.match_type))
                self._rules_table.setItem(row, 2, QTableWidgetItem(match_label))
                pat_item = QTableWidgetItem(rule.pattern)
                pat_item.setForeground(QColor(p.text_secondary))
                self._rules_table.setItem(row, 3, pat_item)
                cat_item = QTableWidgetItem(rule.category)
                cat_item.setIcon(
                    get_category_icon(rule.category, get_category_color(rule.category, p.is_dark), size=14)
                )
                self._rules_table.setItem(row, 4, cat_item)

                # Per-row ↑ / ↓ reorder + delete icon buttons
                ctrl = QWidget()
                ctrl.setStyleSheet("background: transparent;")
                cl = QHBoxLayout(ctrl)
                cl.setContentsMargins(4, 0, 8, 0)
                cl.setSpacing(2)

                up_btn = QPushButton()
                up_btn.setObjectName("IconButton")
                up_btn.setIcon(get_icon("arrow_up", p.text_muted, size=14))
                up_btn.setToolTip("Move rule up")
                up_btn.setEnabled(row > 0)
                up_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                up_btn.clicked.connect(lambda _c=False, r=row: self._move_rule(r, -1))

                down_btn = QPushButton()
                down_btn.setObjectName("IconButton")
                down_btn.setIcon(get_icon("arrow_down", p.text_muted, size=14))
                down_btn.setToolTip("Move rule down")
                down_btn.setEnabled(row < len(rules) - 1)
                down_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                down_btn.clicked.connect(lambda _c=False, r=row: self._move_rule(r, 1))

                del_btn = QPushButton()
                del_btn.setObjectName("IconButton")
                del_btn.setIcon(get_icon("trash", p.danger, size=14))
                del_btn.setToolTip("Delete rule")
                del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                del_btn.clicked.connect(lambda _c=False, r=row: self._remove_rule(r))

                cl.addWidget(up_btn)
                cl.addWidget(down_btn)
                cl.addWidget(del_btn)
                self._rules_table.setCellWidget(row, 5, ctrl)
                self._rules_table.setItem(row, 5, QTableWidgetItem(""))

            self._rules_stack.setCurrentIndex(1 if rules else 0)
        finally:
            self._rules_table.setUpdatesEnabled(True)
            self._building_rules = False

    def _set_rule_enabled(self, row: int, enabled: bool) -> None:
        if self._building_rules or not (0 <= row < len(self._ctx.rules)):
            return
        old = self._ctx.rules[row]
        self._ctx.rules[row] = SortRule(old.name, old.match_type, old.pattern, old.category, enabled)
        self._save_and_reload()

    def _move_rule(self, row: int, delta: int) -> None:
        target = row + delta
        if not (0 <= row < len(self._ctx.rules)) or not (0 <= target < len(self._ctx.rules)):
            return
        self._ctx.rules[row], self._ctx.rules[target] = (
            self._ctx.rules[target],
            self._ctx.rules[row],
        )
        self._save_and_reload()
        self._populate_rules()

    def _remove_rule(self, row: int) -> None:
        if not (0 <= row < len(self._ctx.rules)):
            return
        removed = self._ctx.rules.pop(row)
        self._save_and_reload()
        self._populate_rules()
        self.toast_requested.emit(f"Removed rule '{removed.name}'.", "info")

    def _add_rule(self) -> None:
        name = self._rule_name.text().strip()
        pattern = self._rule_pattern.text().strip()
        match_type = MatchType(self._rule_type.currentData())
        category = self._rule_cat_combo.currentText()
        if not name or not pattern or not category:
            self.toast_requested.emit("Enter a rule name, pattern, and target category.", "warning")
            return
        rule = SortRule(name=name, match_type=match_type, pattern=pattern, category=category)
        self._ctx.rules.append(rule)
        self._save_and_reload()
        self._rule_name.clear()
        self._rule_pattern.clear()
        self._populate_rules()
        self.toast_requested.emit(f"Added rule '{name}'.", "success")

    def _save_and_reload(self) -> None:
        self._ctx.reload_classifier(self._ctx.registry, self._ctx.rules)
        save_registry(self._ctx.paths.categories_file, self._ctx.registry)
        save_rules(self._ctx.paths.rules_file, self._ctx.rules)
        self.classifier_changed.emit()

    def shutdown(self) -> None:
        self._upd_progress_bar.stop()
