<div align="center">

<img src="resources/cinora.svg" alt="Cinora Logo" width="96" height="96" />

# Cinora

**A place for everything.**

[![Version](https://img.shields.io/badge/version-1.0.0-416FCB?style=flat-square)](pyproject.toml)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-2F4F9A?style=flat-square)](#)
[![Python](https://img.shields.io/badge/python-3.12%2B-8FA9E8?style=flat-square)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-B7A6EA?style=flat-square)](LICENSE)

*A lightweight, 100% offline Windows desktop utility that organises your Downloads (or any chosen) folder safely—with live preview, crash-safe SQLite journaling, full undo, automatic monitoring, and duplicate detection.*

</div>

---

## Key Features

| Feature | What It Does |
|---|---|
| **Manual Organiser** | Scan a folder, preview every planned move, exclude individual files, simulate with **Dry-Run**, and execute with live progress & cancel support. |
| **Automatic Monitoring** | Watch your target folder in real time using `watchdog` with multi-tick download-stability checks so active browser downloads are never touched early. |
| **Safe File Movement** | Never overwrites (`name (1).ext` conflict naming), never follows symlinks/junctions, and verifies cross-volume copies with size + SHA-256 before removing the source. |
| **History & One-Click Undo** | Every move is written to SQLite as `PENDING` *before* touching disk. Restore single files or entire sessions (with Rename/Skip conflict handling). |
| **Startup Crash Recovery** | Reconciles interrupted `PENDING` / `UNDO_PENDING` journal entries automatically on launch without ever guessing or deleting user files. |
| **Duplicate Detection** | Groups files by size and verifies with chunked SHA-256. Strictly **identify-only** with quick reveal in Windows Explorer. |
| **Custom Rules & Categories** | Add categories, reassign extensions, and define ordered rules (`Name contains`, `Extension`, `Glob pattern`) persisted to JSON. |
| **Adaptive Themes** | **Auto (Follow Windows)**, **Light**, and **Dark** themes with live OS color-scheme switching. |

---

## Safety Guarantees

Cinora treats personal files as sacred:

1. **Zero silent overwrites** — naming collisions always become `name (1).ext`, `name (2).ext`, etc.
2. **Zero deletion of user data** — duplicate detection is identify-only; the only deletions are verified cross-volume sources and Cinora's own `.cinora-partial-*` staging files.
3. **Top-level scanning only** — subdirectories, symbolic links, Windows junctions/reparse points, hidden/system files, and incomplete downloads (`.crdownload`, `.part`, `.tmp`, etc.) are never moved.
4. **Journal-first execution** — if the SQLite journal write fails, the file is not moved.

See [docs/SAFETY.md](docs/SAFETY.md) for the full specification.

---

## Architecture Overview

```text
cinora/
├── main.py                         # Desktop application entry point
├── cinora.spec                     # PyInstaller standalone .exe spec
├── .github/workflows/release.yml   # Windows CI & v1.0 release pipeline
├── resources/                      # Application icons (SVG, PNG, ICO)
├── scripts/dry_run.py              # Safe CLI dry-run preview tool
├── docs/                           # ARCHITECTURE.md & SAFETY.md
└── src/cinora/
    ├── core/                       # Pure domain logic (categories, rules, classifier, validator, scanner, safe mover)
    ├── services/                   # Organizer, history, undo, crash recovery, stats, config_store, watcher, duplicates
    ├── database/                   # SQLite WAL connection, versioned migrations, compare-and-set repositories
    ├── workers/                    # QThread background workers & MonitorController
    ├── gui/                        # PySide6 MainWindow, theme engine, pages, widgets, dialogs, SVG assets
    └── utils/                      # %LOCALAPPDATA%\Cinora paths, Windows KnownFolder & Startup helpers, hashing, logging
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [DEVELOPMENT.md](DEVELOPMENT.md) for implementation details.

---

## Getting Started

### Option 1: Download Standalone Executable
Download `Cinora.exe` from the [GitHub Releases](https://github.com/Cptmaverick-22/cinora/releases) page and run it directly—no Python installation required.

### Option 2: Run from Source
```powershell
git clone https://github.com/Cptmaverick-22/cinora.git
cd cinora
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
python main.py
```

### Safe CLI Dry-Run
Preview how Cinora classifies any folder without moving a single file:
```powershell
python scripts/dry_run.py C:\path\to\test-folder
```

---

## Testing & Building `.exe`

```powershell
# Run the full automated test suite (uses temporary directories only)
pytest -v

# Build standalone dist\Cinora.exe
pyinstaller --noconfirm cinora.spec
```

---

## License

MIT — see [LICENSE](LICENSE).
