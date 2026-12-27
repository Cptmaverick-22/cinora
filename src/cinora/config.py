"""Application-wide constants."""
from __future__ import annotations

APP_NAME = "Cinora"
APP_TAGLINE = "A place for everything."
APP_VERSION = "2.1.0"
GITHUB_REPO = "Cptmaverick-22/cinora"

# Windows shell identity & single-instance coordination (matches installer/cinora.iss).
APP_USER_MODEL_ID = "Cptmaverick22.Cinora.Desktop"
APP_MUTEX_NAME = r"Local\CinoraDesktopSingleInstance"

# Automatic-monitoring stability defaults.
DEFAULT_STABILITY_CHECKS = 3
DEFAULT_STABILITY_INTERVAL_SECONDS = 1.0
