"""Dialogs for safely resolving undo name conflicts without overwriting."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from cinora.services.undo_manager import ConflictResolution


class ConflictDialog(QDialog):
    """Asks how to resolve an occupied path (Rename or Skip; never overwrite)."""

    def __init__(
        self,
        message: str,
        *,
        title: str = "Restore Conflict",
        rename_label: str = "Restore as Copy (Rename)",
        skip_label: str = "Skip",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(420)
        self.resolution: ConflictResolution | None = None

        text = QLabel(
            f"{message}\n\n"
            "Cinora never overwrites existing files. Choose how to proceed:"
        )
        text.setWordWrap(True)

        rename_btn = QPushButton(rename_label)
        rename_btn.clicked.connect(self._choose_rename)
        skip_btn = QPushButton(skip_label)
        skip_btn.setObjectName("Secondary")
        skip_btn.clicked.connect(self._choose_skip)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("Secondary")
        cancel_btn.clicked.connect(self.reject)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(cancel_btn)
        buttons.addWidget(skip_btn)
        buttons.addWidget(rename_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(16)
        layout.addWidget(text)
        layout.addLayout(buttons)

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
    title: str = "Restore Conflict",
    rename_label: str = "Restore as Copy (Rename)",
    skip_label: str = "Skip",
) -> ConflictResolution | None:
    """Show ConflictDialog and return the chosen ConflictResolution, or None if cancelled."""
    dialog = ConflictDialog(
        message,
        title=title,
        rename_label=rename_label,
        skip_label=skip_label,
        parent=parent,
    )
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return dialog.resolution
    return None
