<div align="center">

<img src="resources/cinora.svg" alt="Cinora Logo" width="96" height="96" />

# Cinora

**A place for everything.**

[![Version](https://img.shields.io/badge/version-2.1.0-3B66D4?style=flat-square)](pyproject.toml)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-2F4F9A?style=flat-square)](#)
[![Python](https://img.shields.io/badge/python-3.12%2B-8FA9E8?style=flat-square)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-B7A6EA?style=flat-square)](LICENSE)

*A lightweight, 100% offline Windows desktop utility that organises your Downloads (or any chosen) folder safely—with live preview, crash-safe SQLite journaling, full undo, automatic monitoring, duplicate detection, and a modern animated UI.*

</div>

---

## Key Features

| Feature | What It Does |
|---|---|
| **Manual Organiser** | Scan a folder, filter live preview results, exclude individual files, simulate with **Dry-Run**, and execute with smooth animated progress & cancel support. |
| **Automatic Monitoring** | Watch your target folder in real time using `watchdog` with multi-tick download-stability checks so active browser downloads are never touched early. |
| **Safe File Movement** | Never overwrites (`name (1).ext` conflict naming), never follows symlinks/junctions, and verifies cross-volume copies with single-pass SHA-256 + read-back verification before removing the source. |
| **History & One-Click Undo** | Every move is written to SQLite as `PENDING` *before* touching disk. Restore single files or entire sessions (with Rename/Skip conflict handling). |
| **Startup Crash Recovery** | Reconciles interrupted `PENDING` / `UNDO_PENDING` journal entries automatically on launch without ever guessing or deleting user files. |
| **Duplicate Detection** | Groups files by size, pre-filters large files (`>128 KB`) with head+tail partial hashing, and confirms exact matches with chunked SHA-256. Strictly **identify-only** with quick Explorer reveal. |
| **Custom Rules & Categories** | Add categories, assign/unassign extensions, reorder priority rules (`Name contains`, `Extension`, `Glob pattern`) per row, and persist safely to JSON. |
| **App Updater** | Offline-first update checker (manual or optional on startup) that detects **both** new versions **and** modified/rebuilt assets on the same version tag, verifies SHA-256, and upgrades in place. |
| **Modern Adaptive UI** | Calm single-elevation hairline cards, crisp HiDPI vector SVG icons, **Auto (Follow Windows)** / **Light** / **Dark** themes with matching Win11 titlebars, responsive collapsing sidebar (`72px` icon rail below `980px`), unboxed status labels, smooth page cross-fades, toggle switches, and floating toast notifications. |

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
├── cinora.spec                     # Optimized PyInstaller spec (onedir default, CINORA_ONEFILE=1 portable)
├── installer/
│   ├── cinora.iss                  # Inno Setup 6 Windows installer wizard (setup.exe)
│   └── version_info.txt            # Windows PE version resource metadata
├── .github/workflows/
│   ├── ci.yml                      # Fast test-only CI (paths-ignore, concurrency, 0 MB artifacts)
│   └── release.yml                 # Tag-only Windows installer build & GitHub Release pipeline
├── CHANGELOG.md                    # Curated release notes read automatically by release.yml
├── resources/                      # Application icons (SVG, PNG, ICO)
├── scripts/
│   ├── build_release.ps1           # Repeatable local build + installer + SHA256SUMS script
│   └── dry_run.py                  # Safe CLI dry-run preview tool
├── docs/                           # ARCHITECTURE.md & SAFETY.md
└── src/cinora/
    ├── core/                       # O(1) categories, rules, pre-compiled classifier, validator, scanner, safe mover
    ├── services/                   # Organizer (cached planning), history (batched queries), undo, recovery, stats, watcher, duplicates (partial pre-hash)
    ├── database/                   # SQLite WAL connection, versioned migrations, compare-and-set repositories
    ├── workers/                    # QThread background workers & MonitorController
    ├── gui/                        # MainWindow, SVG icon library, design tokens, animated pages, skeletons/spinners/bars, dialogs
    └── utils/                      # %LOCALAPPDATA%\Cinora paths, Windows KnownFolder & Startup helpers, hashing, logging
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [DEVELOPMENT.md](DEVELOPMENT.md) for implementation details.

---

## Getting Started

### Option 1: Install as a Windows App (Recommended)
Download **`Cinora-Setup-v2.1.0.exe`** from the [GitHub Releases](https://github.com/Cptmaverick-22/cinora/releases) page and run it:
- Installs per-user by default (no admin UAC prompt required) or optionally for all users
- Adds Start Menu shortcut and optional Desktop icon
- Fast native startup (no temp-folder extraction on every launch)
- Safe uninstaller preserves your `%LOCALAPPDATA%\Cinora` history by default
- Release checksum (SHA-256) is listed directly inside the GitHub Release notes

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

## Testing & Building Release Assets

```powershell
# Run the full automated test suite (uses temporary directories only)
pytest -v

# Build fast onedir bundle (dist\Cinora\Cinora.exe) and smoke-test
pyinstaller --noconfirm cinora.spec
dist\Cinora\Cinora.exe --smoke-test

# Build the Windows installer (requires Inno Setup 6: winget install JRSoftware.InnoSetup)
powershell -ExecutionPolicy Bypass -File scripts\build_release.ps1
```

---

## License

MIT — see [LICENSE](LICENSE).
