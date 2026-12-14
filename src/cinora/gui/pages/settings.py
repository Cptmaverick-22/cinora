"""Settings page: default folder, theme, verification, categories and custom rules."""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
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

from cinora.context import AppContext
from cinora.core.categories import CategoryRegistry
from cinora.core.rules import MatchType, SortRule
from cinora.gui.theme import category_icon
from cinora.gui.widgets.stat_card import Card
from cinora.services.config_store import save_registry, save_rules
from cinora.utils.windows import is_startup_enabled, set_startup_enabled

log = logging.getLogger(__name__)

_MATCH_LABELS = {
    MatchType.NAME_CONTAINS: "Name contains",
    MatchType.EXTENSION: "Extension",
    MatchType.GLOB: "Glob pattern",
}


class SettingsPage(QWidget):
    """Configures folder defaults, safety preferences, categories and custom rules."""

    folder_changed = Signal()
    theme_changed = Signal(str)
    classifier_changed = Signal()
    monitoring_changed = Signal(bool)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._building_rules = False

        title = QLabel("Settings")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Configure your target folder, appearance, categories and custom sorting rules.")
        subtitle.setObjectName("Muted")

        self._banner = QLabel()
        self._banner.setObjectName("Banner")
        self._banner.setWordWrap(True)
        self._banner.hide()

        self._tabs = QTabWidget()
        self._tabs.tabBar().setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._tabs.addTab(self._build_general_tab(), "General && Safety")
        self._tabs.addTab(self._build_categories_tab(), "Categories && Extensions")
        self._tabs.addTab(self._build_rules_tab(), "Custom Rules")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addWidget(self._banner)
        layout.addWidget(self._tabs, 1)

        self.refresh()

    def _build_general_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        tab = QWidget()
        tab.setObjectName("TabBody")
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(2, 6, 8, 6)
        outer.setSpacing(14)

        general_card = Card()
        card_layout = QVBoxLayout(general_card)
        card_layout.setContentsMargins(22, 20, 22, 20)
        card_layout.setSpacing(16)

        heading = QLabel("Workspace & Appearance")
        heading.setObjectName("CardTitle")
        card_layout.addWidget(heading)

        form = QGridLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(14)
        form.setColumnStretch(1, 1)

        folder_lbl = QLabel("Default folder")
        folder_lbl.setObjectName("Muted")
        folder_row = QHBoxLayout()
        folder_row.setSpacing(10)
        self._folder_edit = QLineEdit(str(self._ctx.root))
        self._folder_edit.setReadOnly(True)
        browse_btn = QPushButton("Browse...")
        browse_btn.setObjectName("Secondary")
        browse_btn.clicked.connect(self._browse_folder)
        folder_row.addWidget(self._folder_edit, 1)
        folder_row.addWidget(browse_btn)
        form.addWidget(folder_lbl, 0, 0, Qt.AlignmentFlag.AlignVCenter)
        form.addLayout(folder_row, 0, 1)

        theme_lbl = QLabel("Appearance")
        theme_lbl.setObjectName("Muted")
        self._theme_group = QButtonGroup(self)
        self._theme_group.setExclusive(True)
        self._theme_buttons: dict[str, QPushButton] = {}
        theme_row = QHBoxLayout()
        theme_row.setSpacing(8)
        for mode, label in (("auto", "Auto (System)"), ("light", "Light"), ("dark", "Dark")):
            btn = QPushButton(label)
            btn.setObjectName("SegmentBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, m=mode: self._on_theme_selected(m))
            self._theme_group.addButton(btn)
            self._theme_buttons[mode] = btn
            theme_row.addWidget(btn)
        theme_row.addStretch(1)
        form.addWidget(theme_lbl, 1, 0, Qt.AlignmentFlag.AlignVCenter)
        form.addLayout(theme_row, 1, 1)

        card_layout.addLayout(form)

        safety_card = Card()
        safety_layout = QVBoxLayout(safety_card)
        safety_layout.setContentsMargins(22, 20, 22, 20)
        safety_layout.setSpacing(10)

        safety_title = QLabel("File Safety")
        safety_title.setObjectName("CardTitle")
        self._verify_hash_chk = QCheckBox(
            "Verify SHA-256 checksum on cross-drive copies (recommended)"
        )
        self._verify_hash_chk.toggled.connect(self._on_verify_hash_toggled)
        safety_note = QLabel(
            "Cinora never overwrites existing files, never follows links or junctions, "
            "and records every move in a crash-safe SQLite journal before touching files."
        )
        safety_note.setObjectName("Muted")
        safety_note.setWordWrap(True)

        safety_layout.addWidget(safety_title)
        safety_layout.addWidget(self._verify_hash_chk)
        safety_layout.addWidget(safety_note)

        auto_card = Card()
        auto_layout = QVBoxLayout(auto_card)
        auto_layout.setContentsMargins(22, 20, 22, 20)
        auto_layout.setSpacing(10)
        auto_title = QLabel("Automation & Startup")
        auto_title.setObjectName("CardTitle")
        self._auto_monitor_chk = QCheckBox(
            "Automatically organise newly downloaded files in the watched folder"
        )
        self._auto_monitor_chk.toggled.connect(self._on_auto_monitor_toggled)
        self._startup_chk = QCheckBox("Start Cinora automatically when Windows signs in")
        self._startup_chk.toggled.connect(self._on_startup_toggled)
        auto_layout.addWidget(auto_title)
        auto_layout.addWidget(self._auto_monitor_chk)
        auto_layout.addWidget(self._startup_chk)

        outer.addWidget(general_card)
        outer.addWidget(safety_card)
        outer.addWidget(auto_card)
        outer.addStretch(1)
        scroll.setWidget(tab)
        return scroll

    def _build_categories_tab(self) -> QWidget:
        tab = QWidget()
        tab.setObjectName("TabBody")
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(2, 6, 2, 6)

        cat_card = Card()
        cat_layout = QVBoxLayout(cat_card)
        cat_layout.setContentsMargins(20, 18, 20, 18)
        cat_layout.setSpacing(12)

        cat_header = QHBoxLayout()
        cat_title = QLabel("Category Folders & Extensions")
        cat_title.setObjectName("CardTitle")
        reset_cat_btn = QPushButton("Reset Defaults")
        reset_cat_btn.setObjectName("Secondary")
        reset_cat_btn.clicked.connect(self._reset_categories)
        cat_header.addWidget(cat_title)
        cat_header.addStretch(1)
        cat_header.addWidget(reset_cat_btn)
        cat_layout.addLayout(cat_header)

        self._cat_table = QTableWidget(0, 2)
        self._cat_table.setHorizontalHeaderLabels(["Category", "Extensions"])
        self._cat_table.setAlternatingRowColors(True)
        self._cat_table.setShowGrid(False)
        self._cat_table.setWordWrap(False)
        self._cat_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._cat_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._cat_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._cat_table.verticalHeader().setVisible(False)
        self._cat_table.verticalHeader().setDefaultSectionSize(36)
        cat_hdr = self._cat_table.horizontalHeader()
        cat_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        cat_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        cat_layout.addWidget(self._cat_table, 1)

        add_ext_row = QHBoxLayout()
        add_ext_row.setSpacing(10)
        self._ext_cat_combo = QComboBox()
        self._ext_cat_combo.setMinimumWidth(160)
        self._ext_input = QLineEdit()
        self._ext_input.setPlaceholderText("Extension to assign (e.g. webp, iso)")
        assign_ext_btn = QPushButton("Assign Extension")
        assign_ext_btn.clicked.connect(self._assign_extension)
        new_cat_btn = QPushButton("New Category...")
        new_cat_btn.setObjectName("Secondary")
        new_cat_btn.clicked.connect(self._add_category_inline)
        add_ext_row.addWidget(self._ext_cat_combo)
        add_ext_row.addWidget(self._ext_input, 1)
        add_ext_row.addWidget(assign_ext_btn)
        add_ext_row.addWidget(new_cat_btn)
        cat_layout.addLayout(add_ext_row)

        outer.addWidget(cat_card, 1)
        return tab

    def _build_rules_tab(self) -> QWidget:
        tab = QWidget()
        tab.setObjectName("TabBody")
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(2, 6, 2, 6)

        rules_card = Card()
        rules_layout = QVBoxLayout(rules_card)
        rules_layout.setContentsMargins(20, 18, 20, 18)
        rules_layout.setSpacing(12)

        rules_title = QLabel("Custom Sorting Rules")
        rules_title.setObjectName("CardTitle")
        rules_sub = QLabel("Rules are checked in list order before the default extension categories.")
        rules_sub.setObjectName("Muted")
        rules_layout.addWidget(rules_title)
        rules_layout.addWidget(rules_sub)

        self._rules_table = QTableWidget(0, 5)
        self._rules_table.setHorizontalHeaderLabels(
            ["Enabled", "Rule Name", "Match", "Pattern", "Category"]
        )
        self._rules_table.setAlternatingRowColors(True)
        self._rules_table.setShowGrid(False)
        self._rules_table.setWordWrap(False)
        self._rules_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._rules_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._rules_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._rules_table.verticalHeader().setVisible(False)
        self._rules_table.verticalHeader().setDefaultSectionSize(38)
        rule_hdr = self._rules_table.horizontalHeader()
        rule_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        rule_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        rule_hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        rule_hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        rule_hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self._rules_table.itemChanged.connect(self._on_rule_item_changed)
        self._rules_table.itemSelectionChanged.connect(self._sync_rule_buttons)

        self._rules_empty = QLabel(
            "No custom sorting rules yet. Use the form below to route files by name, extension, or glob pattern."
        )
        self._rules_empty.setObjectName("EmptyState")
        self._rules_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._rules_empty.setWordWrap(True)

        self._rules_stack = QStackedWidget()
        self._rules_stack.addWidget(self._rules_empty)
        self._rules_stack.addWidget(self._rules_table)
        rules_layout.addWidget(self._rules_stack, 1)

        rule_form_top = QHBoxLayout()
        rule_form_top.setSpacing(10)
        self._rule_name = QLineEdit()
        self._rule_name.setPlaceholderText("Rule name (e.g. Invoices)")
        self._rule_type = QComboBox()
        self._rule_type.addItem("Name contains", MatchType.NAME_CONTAINS)
        self._rule_type.addItem("Extension", MatchType.EXTENSION)
        self._rule_type.addItem("Glob pattern", MatchType.GLOB)
        self._rule_type.setMinimumWidth(155)
        self._rule_pattern = QLineEdit()
        self._rule_pattern.setPlaceholderText("Pattern (e.g. invoice, *.bak)")
        rule_form_top.addWidget(self._rule_name, 1)
        rule_form_top.addWidget(self._rule_type)
        rule_form_top.addWidget(self._rule_pattern, 1)

        rule_form_bottom = QHBoxLayout()
        rule_form_bottom.setSpacing(10)
        target_lbl = QLabel("Move to category:")
        target_lbl.setObjectName("Muted")
        self._rule_cat_combo = QComboBox()
        self._rule_cat_combo.setMinimumWidth(170)
        add_rule_btn = QPushButton("Add Rule")
        add_rule_btn.clicked.connect(self._add_rule)
        self._remove_rule_btn = QPushButton("Remove Selected")
        self._remove_rule_btn.setObjectName("Secondary")
        self._remove_rule_btn.setEnabled(False)
        self._remove_rule_btn.clicked.connect(self._remove_selected_rule)
        rule_form_bottom.addWidget(target_lbl)
        rule_form_bottom.addWidget(self._rule_cat_combo)
        rule_form_bottom.addStretch(1)
        rule_form_bottom.addWidget(add_rule_btn)
        rule_form_bottom.addWidget(self._remove_rule_btn)

        rules_layout.addLayout(rule_form_top)
        rules_layout.addLayout(rule_form_bottom)

        outer.addWidget(rules_card, 1)
        return tab

    def refresh(self) -> None:
        self._folder_edit.setText(str(self._ctx.root))
        self._folder_edit.setCursorPosition(0)
        self._sync_theme_combo()
        self._verify_hash_chk.blockSignals(True)
        self._verify_hash_chk.setChecked(self._ctx.verify_hash)
        self._verify_hash_chk.blockSignals(False)
        self._auto_monitor_chk.blockSignals(True)
        self._auto_monitor_chk.setChecked(self._ctx.auto_monitor)
        self._auto_monitor_chk.blockSignals(False)
        self._startup_chk.blockSignals(True)
        self._startup_chk.setChecked(is_startup_enabled())
        self._startup_chk.blockSignals(False)
        self._populate_categories()
        self._populate_rules()

    def _sync_theme_combo(self) -> None:
        button = self._theme_buttons.get(self._ctx.theme) or self._theme_buttons["auto"]
        button.setChecked(True)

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
        self._show_banner(f"Default folder updated to {chosen}.")

    def _on_theme_selected(self, theme: str) -> None:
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
            self._startup_chk.setChecked(not checked)
            self._startup_chk.blockSignals(False)
            self._show_banner(f"Could not update Windows startup setting: {exc}")

    def _populate_categories(self) -> None:
        names = self._ctx.registry.names
        self._cat_table.setRowCount(len(names))
        for row, name in enumerate(names):
            exts = ", ".join(sorted(self._ctx.registry.extensions(name))) or "—"
            self._cat_table.setItem(row, 0, QTableWidgetItem(f"{category_icon(name)}  {name}"))
            self._cat_table.setItem(row, 1, QTableWidgetItem(exts))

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
            self._show_banner(f"Assigned '.{ext.lstrip('.').lower()}' to {category}.")
        except (ValueError, KeyError) as exc:
            self._show_banner(str(exc))

    def _add_category_inline(self) -> None:
        name, ok = QInputDialog.getText(self, "New Category", "Category folder name:")
        if not ok or not name.strip():
            return
        try:
            self._ctx.registry.add_category(name)
            self._save_and_reload()
            self._populate_categories()
            self._show_banner(f"Added category '{name.strip()}'.")
        except ValueError as exc:
            self._show_banner(str(exc))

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
        self._show_banner("Categories restored to defaults.")

    def _populate_rules(self) -> None:
        self._building_rules = True
        try:
            rules = self._ctx.rules
            self._rules_table.setRowCount(len(rules))
            for row, rule in enumerate(rules):
                chk = QTableWidgetItem()
                chk.setFlags(
                    Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsSelectable
                )
                chk.setCheckState(
                    Qt.CheckState.Checked if rule.enabled else Qt.CheckState.Unchecked
                )
                self._rules_table.setItem(row, 0, chk)
                self._rules_table.setItem(row, 1, QTableWidgetItem(rule.name))
                match_label = _MATCH_LABELS.get(MatchType(rule.match_type), str(rule.match_type))
                self._rules_table.setItem(row, 2, QTableWidgetItem(match_label))
                self._rules_table.setItem(row, 3, QTableWidgetItem(rule.pattern))
                self._rules_table.setItem(row, 4, QTableWidgetItem(rule.category))
            self._rules_stack.setCurrentIndex(1 if rules else 0)
            self._sync_rule_buttons()
        finally:
            self._building_rules = False

    def _sync_rule_buttons(self) -> None:
        has_selection = bool(self._ctx.rules) and self._rules_table.currentRow() >= 0
        self._remove_rule_btn.setEnabled(has_selection)

    def _on_rule_item_changed(self, item: QTableWidgetItem) -> None:
        if self._building_rules or item.column() != 0:
            return
        row = item.row()
        if row < 0 or row >= len(self._ctx.rules):
            return
        old = self._ctx.rules[row]
        enabled = item.checkState() == Qt.CheckState.Checked
        self._ctx.rules[row] = SortRule(
            old.name, old.match_type, old.pattern, old.category, enabled
        )
        self._save_and_reload()

    def _add_rule(self) -> None:
        name = self._rule_name.text().strip()
        pattern = self._rule_pattern.text().strip()
        match_type = MatchType(self._rule_type.currentData())
        category = self._rule_cat_combo.currentText()
        if not name or not pattern or not category:
            self._show_banner("Enter a rule name, pattern and target category.")
            return
        rule = SortRule(name=name, match_type=match_type, pattern=pattern, category=category)
        self._ctx.rules.append(rule)
        self._save_and_reload()
        self._rule_name.clear()
        self._rule_pattern.clear()
        self._populate_rules()
        self._show_banner(f"Added rule '{name}'.")

    def _remove_selected_rule(self) -> None:
        row = self._rules_table.currentRow()
        if row < 0 or row >= len(self._ctx.rules):
            return
        removed = self._ctx.rules.pop(row)
        self._save_and_reload()
        self._populate_rules()
        self._show_banner(f"Removed rule '{removed.name}'.")

    def _save_and_reload(self) -> None:
        self._ctx.reload_classifier(self._ctx.registry, self._ctx.rules)
        save_registry(self._ctx.paths.categories_file, self._ctx.registry)
        save_rules(self._ctx.paths.rules_file, self._ctx.rules)
        self.classifier_changed.emit()

    def _show_banner(self, text: str) -> None:
        self._banner.setText(text)
        self._banner.show()
