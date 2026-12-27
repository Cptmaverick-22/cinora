# Cinora — Development Document

**Tagline:** *A place for everything.*
**Document updated:** 28 December 2026
**Current version:** 2.1.0

---

## 1. Project Overview

Cinora is a lightweight, 100% offline desktop utility for **Windows 10 and Windows 11** that organises a user's Downloads (or any chosen) folder safely into category folders, journals every move in SQLite, detects duplicate files, monitors incoming downloads, and supports full single-file and session undo.

### Safety Principles (Highest Priority)

1. Never permanently delete user files.
2. Never silently overwrite an existing file (conflicts become `name (1).ext`).
3. Never move a file that is still downloading.
4. Never follow symbolic links, junctions, or reparse points.
5. Never report a move as successful before verifying it.
6. Keep the original file if anything fails.
7. Record every operation before touching disk so it can be undone and recovered after a crash.

### Technology Stack

| Part | Technology |
|---|---|
| Language | Python 3.12+ (developed on 3.14.4) |
| Interface | `PySide6-Essentials` (QtCore, QtGui, QtWidgets, QtSvg) |
| Database | SQLite (WAL, `synchronous=FULL`, foreign keys) |
| Folder watching | `watchdog` |
| File operations & hashing | `pathlib`, `shutil`, `os`, `hashlib` (SHA-256) |
| Testing | `pytest` (including offscreen PySide6 GUI tests) |
| Packaging & Installer | PyInstaller (`onedir` + optional portable `onefile`) + Inno Setup 6 (`setup.exe`) |

---

## 2. Project Structure

```text
cinora/
├── main.py                         Entry point
├── requirements.txt                Runtime packages (PySide6-Essentials, watchdog)
├── requirements-dev.txt            Adds pytest and PyInstaller
├── pyproject.toml                  Version (single source of truth) and pytest settings
├── cinora.spec                     PyInstaller spec (onedir default, CINORA_ONEFILE=1 portable)
├── installer/
│   ├── cinora.iss                  Inno Setup 6 wizard script (Cinora-Setup-v<ver>.exe)
│   └── version_info.txt            Windows PE version metadata
├── scripts/
│   ├── build_release.ps1           End-to-end build, smoke test, installer & SHA256SUMS
│   └── dry_run.py                  Safe CLI preview tool (moves nothing)
├── .github/workflows/
│   ├── ci.yml                      Fast test-only CI (no installer builds, 0 MB artifacts)
│   └── release.yml                 Tag-only installer build & GitHub Release (setup.exe only)
├── CHANGELOG.md                    Versioned release notes read by release.yml
├── resources/                      App icon (cinora.svg, cinora.png, cinora.ico)
├── docs/                           ARCHITECTURE.md, SAFETY.md
├── tests/                          Automated unit, service, worker, optimization & GUI tests
└── src/cinora/
    ├── app.py                      Single-instance guard, AppUserModelID, CLI flags, startup
    ├── config.py                   Version, Windows shell/mutex IDs, watcher defaults
    ├── context.py                  Shared GUI AppContext
    ├── core/                       Pure domain logic (O(1) categories, rules, pre-compiled classifier, validator, scanner, 2-pass copy-and-hash mover)
    ├── services/                   Organizer (cached planning), history (batched queries), undo, recovery (cached partial scan), stats, config_store, watcher (cached root), duplicates (partial pre-hash)
    ├── database/                   WAL connection, versioned schema, compare-and-set repos
    ├── workers/                    QThread workers & MonitorController
    ├── gui/
    │   ├── icons.py                Cached theme-aware SVG icon library (HiDPI)
    │   ├── theme.py                Light/Dark design tokens & modern stylesheet
    │   ├── main_window.py          Animated navigation shell + Win11 titlebar sync
    │   ├── assets/                 Checkbox & dropdown SVG assets for QSS
    │   ├── pages/                  dashboard.py, organiser.py, duplicates.py, history.py, settings.py
    │   ├── widgets/                animations.py, animated_stack.py, loading.py, badges.py, empty_state.py, sidebar.py, stat_card.py, category_chart.py
    │   └── dialogs/                conflict_dialog.py
    └── utils/                      paths.py, windows.py, hashing.py, formatting.py, logging.py
```

### Local App Data (`%LOCALAPPDATA%\Cinora\`)

```text
%LOCALAPPDATA%\Cinora\
├── database\cinora.db      History journal and settings
├── logs\cinora.log         Rotating log file (1 MB x 3)
├── backups\                Automatic database backups (keeps newest 5)
└── config\
    ├── categories.json     Editable categories and extension mappings
    └── rules.json          Ordered custom sorting rules
```

---

## 3. Release History & Milestones

| Version | Highlights |
|---|---|
| `v1.0.0` | Core engine, SQLite crash-safe journal, undo & recovery, 5-page PySide6 UI, `watchdog` auto-monitoring, SHA-256 duplicate detection, standalone PyInstaller `Cinora.exe`. |
| `v2.1.0` | **AI Studio v2.1 UI Redesign**: calm single-elevation hairline `Card`, slate-indigo responsive `Sidebar` (collapses to `72px` below `980px`), unclipped `EmptyState`, unboxed `StatusLabel`, floating `ToastBanner`, grouped SHA-256 `DuplicatesPage` cards, segmented `OrganiserPage` filters (`All / Ready / Excluded / Skipped`), relative `HistoryPage` paths (`46px` rows), clean full-row table selection, single-row rule builder with per-row `ToggleSwitch` + `↑`/`↓` reorder + delete, and Win11 DWM titlebar sync. **App Updater**: stdlib HTTPS GitHub Releases updater (`services/updater.py`, `workers/updater_worker.py`) supporting newer versions **and** modified/rebuilt assets on the same version tag (`SHA-256`, `asset.id`, `updated_at`, `size`, `release.id`, stamped `build_info.json`), verified download, and `/CLOSEAPPLICATIONS` in-place upgrade (startup check OFF by default). |
| `v2.0.0` | **Full optimization**: `PySide6-Essentials` + excluded Qt addons, `onedir` bundle + Inno Setup `setup.exe`, single-instance mutex, `AppUserModelID`, PE metadata, O(1) extension index, pre-compiled classifier rules, 2-pass copy-and-hash, cached `build_plan()` & `recovery` scans, partial head+tail duplicate pre-hash, batched SQL session-count query, cached watcher root, and quota-optimized split `ci.yml` / `release.yml`. |

---

## 4. Known Limitations

- Real cloud-placeholder locks (e.g., OneDrive Files On-Demand) and live NTFS junction edge cases remain conservatively skipped rather than specially handled.
- Crash recovery matches files by name and size rather than content hash, so ambiguous cases are reported for manual review instead of guessed.
- Optional Windows code signing is not configured (SmartScreen may show an "unknown publisher" prompt for unsigned community builds).

---

## 5. Setup, Test, and Build

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
pytest -v
python main.py
```

Build the official Windows installer locally (requires Inno Setup 6):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_release.ps1
```

Official GitHub Releases publish **only `Cinora-Setup-v<version>.exe`** (no direct standalone `Cinora.exe`). The `release.yml` workflow verifies the tag matches `pyproject.toml`, prints the installer's SHA-256 checksum inside the release notes (from `CHANGELOG.md`), skips redundant `upload-artifact` storage on tag pushes (**0 MB** Actions quota), and caps manual `workflow_dispatch` artifacts at **`retention-days: 1`**. Routine commits and PRs run the lightweight test-only `ci.yml` workflow with `paths-ignore`, `concurrency` cancellation, and `timeout-minutes: 10`.

Safe preview of any test folder (never moves files):

```powershell
python scripts\dry_run.py C:\path\to\test-folder
```

### Rules for Developing Safely

- Tests use temporary directories only and must never touch the real Downloads folder.
- Use a scratch folder with copied files for any manual move test.
- Keep this document, [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), and [docs/SAFETY.md](docs/SAFETY.md) aligned with the code.
