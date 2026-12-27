"""Polished centered empty-state widget with vector icon disc and optional CTA."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from cinora.gui.icons import get_icon, icon_pixmap
from cinora.gui.theme import tokens_for
from cinora.gui.widgets.badges import StatusBadge


class EmptyStateWidget(QWidget):
    """Consistent friendly empty state across all Cinora pages."""

    action_clicked = Signal()

    def __init__(
        self,
        icon_name: str,
        title: str,
        description: str,
        *,
        cta_text: str | None = None,
        cta_icon: str | None = None,
        badge_text: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._cta_icon = cta_icon
        self._theme = "auto"

        self._icon_badge = QLabel()
        self._icon_badge.setFixedSize(56, 56)
        self._icon_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._title_lbl = QLabel(title)
        self._title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._desc_lbl = QLabel(description)
        self._desc_lbl.setObjectName("Muted")
        self._desc_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._desc_lbl.setWordWrap(True)
        self._desc_lbl.setMaximumWidth(420)

        self._badge: StatusBadge | None = None
        self._cta_btn: QPushButton | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 32, 24, 32)
        layout.setSpacing(10)
        layout.addStretch(1)
        layout.addWidget(self._icon_badge, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self._title_lbl, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self._desc_lbl, 0, Qt.AlignmentFlag.AlignHCenter)

        if badge_text:
            self._badge = StatusBadge(badge_text, variant="success")
            layout.addSpacing(2)
            layout.addWidget(self._badge, 0, Qt.AlignmentFlag.AlignHCenter)

        if cta_text:
            self._cta_btn = QPushButton(cta_text)
            self._cta_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._cta_btn.clicked.connect(self.action_clicked)
            layout.addSpacing(6)
            layout.addWidget(self._cta_btn, 0, Qt.AlignmentFlag.AlignHCenter)

        layout.addStretch(1)
        self._apply_visuals()

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self._apply_visuals()

    def set_content(self, title: str, description: str) -> None:
        self._title_lbl.setText(title)
        self._desc_lbl.setText(description)

    def _apply_visuals(self) -> None:
        t = tokens_for(self._theme)
        self._icon_badge.setStyleSheet(
            f"background: {t['primary_soft']}; border: 1px solid {t['border']}; border-radius: 28px;"
        )
        self._icon_badge.setPixmap(icon_pixmap(self._icon_name, t["primary"], size=26))
        self._title_lbl.setStyleSheet(f"font-size: 12pt; font-weight: 700; color: {t['text']};")
        if self._badge is not None:
            self._badge.set_theme(self._theme)
        if self._cta_btn is not None and self._cta_icon:
            self._cta_btn.setIcon(get_icon(self._cta_icon, "#FFFFFF", size=15))
