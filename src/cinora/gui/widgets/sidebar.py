"""Left navigation sidebar."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QFrame, QLabel, QPushButton, QVBoxLayout, QWidget

from cinora.config import APP_NAME, APP_TAGLINE


class Sidebar(QFrame):
    """App name, navigation buttons and a theme switch."""

    page_selected = Signal(int)
    theme_toggled = Signal()

    def __init__(self, items: list[tuple[str, str]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(220)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 22, 16, 16)
        layout.setSpacing(4)

        name = QLabel(APP_NAME)
        name.setObjectName("AppName")
        tagline = QLabel(APP_TAGLINE)
        tagline.setObjectName("Tagline")
        layout.addWidget(name)
        layout.addWidget(tagline)
        layout.addSpacing(22)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        for index, (icon, label) in enumerate(items):
            button = QPushButton(f"{icon}   {label}")
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            self._group.addButton(button, index)
            layout.addWidget(button)
        self._group.idClicked.connect(self.page_selected)

        layout.addStretch(1)
        self._theme_button = QPushButton()
        self._theme_button.setObjectName("NavButton")
        self._theme_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_button.clicked.connect(self.theme_toggled)
        layout.addWidget(self._theme_button)

    def select(self, index: int) -> None:
        """Highlight a page button (does not emit page_selected)."""
        button = self._group.button(index)
        if button is not None:
            button.setChecked(True)

    def set_theme_name(self, theme: str) -> None:
        """Show the active theme mode and what clicking it will cycle to."""
        if theme == "auto":
            self._theme_button.setText("🖥️   Theme: Auto")
            self._theme_button.setToolTip("Following system theme — click for Light")
        elif theme == "light":
            self._theme_button.setText("☀️   Theme: Light")
            self._theme_button.setToolTip("Light theme — click for Dark")
        else:
            self._theme_button.setText("🌙   Theme: Dark")
            self._theme_button.setToolTip("Dark theme — click for Auto")