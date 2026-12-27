"""Undo ConflictDialog matching the AI Studio v2.1 design & Rename/Skip/Cancel contract."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from cinora.gui.icons import render_pixmap
from cinora.gui.theme import ThemePalette, get_palette
from cinora.services.undo_manager import ConflictResolution


class ConflictDialog(QDialog):
    """Asks how to resolve an occupied path (Rename or Skip; never overwrite)."""

    def __init__(
        self,
        message: str,
        *,
        original_name: str = "",
        renamed_name: str = "",
        title: str = "File already exists at destination",
        rename_label: str = "Rename & Restore",
        skip_label: str = "Skip File",
        palette: ThemePalette | None = None,
        theme: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        p = palette or get_palette(theme)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(440)
        self.resolution: ConflictResolution | None = None
        self.setStyleSheet(f"QDialog {{ background-color: {p.surface}; color: {p.text_primary}; }}")

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)

        head = QHBoxLayout()
        head.setSpacing(12)
        icon_lbl = QLabel()
        icon_lbl.setFixedSize(40, 40)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setPixmap(render_pixmap("alert", p.warning, size=20))
        icon_lbl.setStyleSheet(f"background-color: {p.warning_soft}; border-radius: 10px;")

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        heading = QLabel(title)
        heading.setStyleSheet(f"font-size: 15px; font-weight: 600; color: {p.text_primary};")
        sub = QLabel("Cinora never overwrites existing files.")
        sub.setStyleSheet(f"font-size: 12px; color: {p.text_muted};")
        text_col.addWidget(heading)
        text_col.addWidget(sub)
        head.addWidget(icon_lbl)
        head.addLayout(text_col, 1)
        root.addLayout(head)

        box = QWidget()
        box.setStyleSheet(
            f"background-color: {p.surface_subtle}; border: 1px solid {p.border}; border-radius: 10px;"
        )
        bl = QVBoxLayout(box)
        bl.setContentsMargins(14, 12, 14, 12)
        bl.setSpacing(6)
        if original_name or renamed_name:
            bl.addWidget(self._make_caption("Original file", p))
            orig = QLabel(original_name or message)
            orig.setWordWrap(True)
            orig.setStyleSheet(
                f'font-family: "Cascadia Mono", "Consolas", monospace; font-size: 12px; color: {p.text_primary}; border: none;'
            )
            bl.addWidget(orig)
            if renamed_name:
                bl.addSpacing(4)
                bl.addWidget(self._make_caption("If renamed", p))
                ren = QLabel(renamed_name)
                ren.setWordWrap(True)
                ren.setStyleSheet(
                    f'font-family: "Cascadia Mono", "Consolas", monospace; font-size: 12px; color: {p.accent}; border: none;'
                )
                bl.addWidget(ren)
        else:
            msg_lbl = QLabel(message)
            msg_lbl.setWordWrap(True)
            msg_lbl.setStyleSheet(f"font-size: 13px; color: {p.text_primary}; border: none;")
            bl.addWidget(msg_lbl)
        root.addWidget(box)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addStretch(1)

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("GhostButton")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)

        skip_btn = QPushButton(skip_label)
        skip_btn.setObjectName("SecondaryButton")
        skip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        skip_btn.clicked.connect(self._choose_skip)

        rename_btn = QPushButton(rename_label)
        rename_btn.setObjectName("PrimaryButton")
        rename_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        rename_btn.clicked.connect(self._choose_rename)

        actions.addWidget(cancel_btn)
        actions.addWidget(skip_btn)
        actions.addWidget(rename_btn)
        root.addLayout(actions)

    def _make_caption(self, text: str, p: ThemePalette) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"font-size: 11px; color: {p.text_muted}; border: none;")
        return lbl

    def _choose_rename(self) -> None:
        self.resolution = ConflictResolution.RENAME
        self.accept()

    def _choose_skip(self) -> None:
        self.resolution = ConflictResolution.SKIP
        self.accept()


def ask_conflict_resolution(
    parent: QWidget | None,
    message: str,
    *,
    original_name: str = "",
    renamed_name: str = "",
    title: str = "File already exists at destination",
    rename_label: str = "Rename & Restore",
    skip_label: str = "Skip File",
    theme: str = "light",
) -> ConflictResolution | None:
    """Show ConflictDialog and return ConflictResolution, or None if cancelled."""
    dialog = ConflictDialog(
        message,
        original_name=original_name,
        renamed_name=renamed_name,
        title=title,
        rename_label=rename_label,
        skip_label=skip_label,
        theme=theme,
        parent=parent,
    )
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return dialog.resolution
    return None
