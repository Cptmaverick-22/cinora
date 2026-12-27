"""Polished modal dialog for safely resolving undo conflicts without overwriting."""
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

from cinora.gui.icons import icon_pixmap
from cinora.gui.theme import tokens_for
from cinora.gui.widgets.animations import fade_in_widget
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
        theme: str = "auto",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(440)
        self.resolution: ConflictResolution | None = None
        t = tokens_for(theme)

        icon_lbl = QLabel()
        icon_lbl.setFixedSize(40, 40)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setStyleSheet(f"background: {t['warning_bg']}; border-radius: 20px;")
        icon_lbl.setPixmap(icon_pixmap("alert_triangle", t["warning"], size=20))

        heading = QLabel(title)
        heading.setObjectName("CardTitle")
        text = QLabel(
            f"{message}\n\n"
            "Cinora never overwrites existing files. Choose how to proceed:"
        )
        text.setObjectName("Secondary")
        text.setWordWrap(True)

        header = QHBoxLayout()
        header.setSpacing(14)
        body = QVBoxLayout()
        body.setSpacing(6)
        body.addWidget(heading)
        body.addWidget(text)
        header.addWidget(icon_lbl, 0, Qt.AlignmentFlag.AlignTop)
        header.addLayout(body, 1)

        rename_btn = QPushButton(rename_label)
        rename_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        rename_btn.clicked.connect(self._choose_rename)
        skip_btn = QPushButton(skip_label)
        skip_btn.setObjectName("Secondary")
        skip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        skip_btn.clicked.connect(self._choose_skip)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("Secondary")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        buttons.addWidget(cancel_btn)
        buttons.addWidget(skip_btn)
        buttons.addWidget(rename_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(18)
        layout.addLayout(header)
        layout.addLayout(buttons)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        fade_in_widget(self, duration=130, start=0.25)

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
    theme: str = "auto",
) -> ConflictResolution | None:
    """Show ConflictDialog and return the chosen ConflictResolution, or None if cancelled."""
    dialog = ConflictDialog(
        message,
        title=title,
        rename_label=rename_label,
        skip_label=skip_label,
        theme=theme,
        parent=parent,
    )
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return dialog.resolution
    return None
