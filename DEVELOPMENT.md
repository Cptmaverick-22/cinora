# Cinora — Development Document

**Tagline:** *A place for everything.*
**Document updated:** 14 December 2026
**Current version:** 1.0.0

---

## 1. Project name

**Cinora**

## 2. Project description

Cinora is a lightweight desktop application for **Windows 10 and Windows 11** that keeps the user's Downloads folder tidy. It sorts files into category folders (Documents, Images, Videos, Archives, Installers and so on), remembers everything it does, and can undo it.

Cinora works completely **offline**. It needs no account, cloud service or network connection.

### Main features (planned for version 1.0)

| Feature | Description |
|---|---|
| Manual organisation | Scan a folder, preview every proposed move, exclude files, confirm, then organise. |
| Automatic organisation | Watch the Downloads folder and organise new files once they have finished downloading. |
| Categorisation | Extension-based categories that can be configured, extended and overridden with custom rules. |
| Duplicate detection | Find identical files using SHA-256. Identification only; nothing is deleted. |
| Undo and history | Every move is recorded. Undo single files or a whole session. |
| Statistics | A dashboard with file counts, storage used and category distribution. |
| Themes | Light and dark modes with a consistent design. |

### Safety principles (highest priority)

Cinora handles personal files, so data safety comes before convenience.

1. Never permanently delete user files.
2. Never silently overwrite an existing file (conflicts become `name (1).ext`).
3. Never move a file that is still downloading.
4. Never follow symbolic links or junctions.
5. Never report a move as successful before verifying it.
6. Keep the original file if anything fails.
7. Record every operation so it can be undone and recovered after a crash.

### Technology stack

| Part | Technology |
|---|---|
| Language | Python 3.12 or newer (developed on 3.14.4) |
| Interface | PySide6 (Qt) |
| Database | SQLite |
| Folder watching | watchdog (Phase 4) |
| File operations and hashing | pathlib, shutil, os, hashlib (SHA-256) |
| Testing | pytest |
| Packaging | PyInstaller, then an Inno Setup installer (Phase 6) |

---

## 3. Project structure

```
cinora/
├── main.py                     Starts the application
├── requirements.txt            Runtime packages (PySide6, watchdog)
├── requirements-dev.txt        Adds pytest and PyInstaller
├── pyproject.toml              Project and pytest settings
├── README.md  LICENSE  .gitignore
│
├── src/cinora/
│   ├── app.py                  Start-up: database, recovery, theme, main window
│   ├── config.py               Application constants
│   ├── context.py              Shared objects used by the GUI
│   │
│   ├── core/                   Pure logic, no GUI, no database
│   │   ├── categories.py       Default categories and the editable category registry
│   │   ├── rules.py            Custom sorting rules
│   │   ├── classifier.py       Decides a file's category (by name only)
│   │   ├── validator.py        Safe names, temporary-download and link checks
│   │   ├── file_scanner.py     Finds files that are safe to organise
│   │   └── file_operations.py  Safe move: no overwrite, verified copy across drives
│   │
│   ├── services/               Application logic built on core
│   │   ├── config_store.py     JSON persistence for categories and rules
│   │   ├── duplicates.py       Identify-only size + SHA-256 duplicate finder
│   │   ├── organizer.py        Builds the preview plan and executes it
│   │   ├── history_manager.py  Journal of every move and session history
│   │   ├── undo_manager.py     Undo one file or a whole session
│   │   ├── recovery.py         Repairs the journal after a crash
│   │   ├── statistics.py       Numbers for the dashboard
│   │   └── watcher.py          watchdog folder monitor with download-stability checks
│   │
│   ├── database/
│   │   ├── connection.py       Connections, transactions, backups, corruption handling
│   │   ├── schema.py           Tables and versioned migrations
│   │   └── repositories.py     Reading and writing operations, movements, settings
│   │
│   ├── gui/
│   │   ├── theme.py            Colours, Auto/Light/Dark styles, category icons
│   │   ├── main_window.py      Window with sidebar, animated transitions and pages
│   │   ├── assets/             SVG icons for checkboxes and dropdown chevrons
│   │   ├── pages/              dashboard.py, organiser.py, duplicates.py, history.py, settings.py
│   │   ├── widgets/            sidebar.py, stat_card.py, category_chart.py
│   │   └── dialogs/            conflict_dialog.py
│   │
│   ├── workers/
│   │   ├── base.py             Background-thread helpers and progress signals
│   │   ├── scan_worker.py      Background statistics and preview plan workers
│   │   ├── organize_worker.py  Background plan execution with SQLite journal
│   │   ├── undo_worker.py      Background single-file and session undo workers
│   │   ├── duplicate_worker.py Background SHA-256 duplicate scanner
│   │   └── monitor_worker.py   Qt controller bridging FolderWatcher signals
│   │
│   └── utils/
│       ├── paths.py            %LOCALAPPDATA%\Cinora folders
│       ├── windows.py          Finds the real Downloads folder & startup integration
│       ├── hashing.py          SHA-256 helper
│       ├── formatting.py       File sizes and local time text
│       └── logging.py          Log file set-up
│
├── resources/                  Application icon (cinora.svg, cinora.png, cinora.ico)
├── cinora.spec                 PyInstaller standalone .exe build configuration
├── .github/workflows/          CI & v1.0 GitHub Release workflow
├── scripts/dry_run.py          Developer tool: shows what Cinora would do, moves nothing
├── tests/                      Automated tests (use temporary folders only)
└── docs/                       ARCHITECTURE.md, SAFETY.md
```

### Where Cinora stores its own data

```
%LOCALAPPDATA%\Cinora\
├── database\cinora.db      History and settings
├── logs\cinora.log         Log file
├── backups\                Automatic database backups
└── config\                 Reserved for settings files
```

### Differences from the original specification

| Specification | What was done | Reason |
|---|---|---|
| `light.qss` and `dark.qss` files | One stylesheet template in `gui/theme.py` with a colour table per theme | One place to change colours; no extra files to package. |
| Separate preview dialog | Preview table will sit on the Organiser page | Easier to use than a pop-up. |
| — | Added `services/recovery.py`, `context.py`, `workers/base.py` | Needed for crash recovery, shared GUI objects and safe background threads. |

---

## 4. Progress so far

### Summary

| Phase | Work | Status |
|---|---|---|
| 1. Foundation | Categories, classifier, scanner, safe file moves, dry-run | **Done.** Verified on Windows. |
| 2. Database and Recovery | SQLite journal, history, undo, crash recovery | **Done.** Verified on Windows. |
| 3. GUI, Step A & B | Dashboard, Organiser, History/Undo, Settings, Auto/Light/Dark themes | **Done.** Verified on Windows. |
| 4. Automatic monitoring | `watchdog` watcher, stability checks, pause/resume, live Dashboard status | **Done.** Verified on Windows. |
| 5. Duplicate detection | Size grouping + SHA-256 results page (identify-only), Explorer reveal | **Done.** Verified on Windows. |
| 6. Packaging and release | App icon, Windows startup option, PyInstaller `.exe`, GitHub Actions release v1.0.0 | **Done.** Verified on Windows. |

### Phase 1 — Foundation (done)

- Eleven default categories with editable extensions, plus custom rules (by extension, by name text, or by pattern).
- Classification uses the file name only. Files are never opened or run.
- Scanner reads one folder level and skips links, hidden and system files, and unfinished downloads.
- Preview plan with conflict detection, per-file exclusion and dry-run.
- Safe mover: never overwrites, names conflicts `name (1).ext`, verifies results, and copies across drives with a size check and SHA-256 check before the original is removed.

**Verified on Windows (Python 3.14.4):**
- 69 of 70 tests passed. The one failure was a mistake in the test (slash direction in a path), not in Cinora, and the fix was supplied.
- `scripts/dry_run.py` classified 11 real test files correctly.
- A real move of those 11 files finished with `11 moved, 0 failed`.

### Phase 2 — Database and Recovery (done in code)

- SQLite database with versioned tables, integrity checks, backups, and safe handling of a damaged file (it is renamed, never deleted).
- Every move is written to the journal as `PENDING` **before** the file is touched.
- Undo for one file or a whole session. If the original name is taken, undo reports a conflict and never overwrites.
- Start-up recovery fixes entries left unfinished by a crash. It only reads the disk and updates the journal; it never moves or deletes files.

**Verified so far:** Verified on Windows (Python 3.14.4) as part of the full test suite (`136 passed`).

### Phase 3, Steps A & B — GUI foundation, Organiser, History and Settings (done)

- Main window with sidebar navigation (Dashboard, Organiser, Duplicates, History, Settings).
- **Auto (follow Windows system theme)**, Light, and Dark themes using the planned palette (#416FCB, #8FA9E8, #B7A6EA, #F0F4FC), reacting live to OS color-scheme changes (`QStyleHints.colorSchemeChanged`). The choice is saved.
- Dashboard with real numbers: total files, storage used, files waiting, category distribution, last session and recent activity. Automatic monitoring is shown as "Off" because it arrives in Phase 4.
- **Organiser** page: folder picker, background scan, preview table with per-file checkboxes, conflict indicators, dry-run toggle, confirmation prompt, progress bar, empty-state guidance, and cancel.
- **History** page: session browser, per-session movement details, single-file undo, whole-session undo, empty-state guidance, and `ConflictDialog` (`Rename` / `Skip`, never overwrite).
- **Settings** page: clean 3-tab layout (`General & Safety`, `Categories & Extensions`, `Custom Rules`) for default folder, segmented Appearance selector (`Auto (System)` / `Light` / `Dark`), cross-volume SHA-256 verification toggle, category/extension editor, and custom sorting rules persisted to `config/categories.json` and `config/rules.json`.
- UI polish (Windows Qt Fusion): fixed `QScrollArea` viewport/body background rendering under `Card` drop shadows, eliminated black popup corners on `QComboBox` menus, added SVG checkbox/combobox indicators (`gui/assets/`), removed gridlines and dotted focus outlines, and fixed empty-state/table formatting.
- Background worker system (`StatsWorker`, `ScanPlanWorker`, `OrganizeWorker`, `UndoMovementWorker`, `UndoSessionWorker`) using thread-local SQLite connections.
- Start-up finds the real Downloads folder through the Windows API, opens the database, runs recovery, loads persisted categories/rules, and takes a backup at exit.
- Duplicates still shows a placeholder page until Phase 5.

**Verified so far:** 136 tests passing on Windows (`tests/test_config_store.py`, `tests/test_workers.py`, `tests/test_gui_pages.py` running PySide6 offscreen alongside all Phase 1–2 tests).

### Phase 4, 5 & 6 — Monitoring, Duplicates, Animations & v1.0 Release (done)

- **Responsive `900x600` UI & smooth animations**: Scrollable Dashboard body preventing chart/activity overlap, bounded `HistoryPage` columns so `Undo` stays visible without horizontal scrolling, two-row `OrganiserPage` toolbar, smooth `CategoryChart` bar animations, and `150ms` page cross-fade transitions.
- **Automatic monitoring (`services/watcher.py`, `workers/monitor_worker.py`)**: Uses `watchdog` non-recursively with multi-tick `(size, mtime_ns)` stability checks before moving files through `OperationMode.AUTOMATIC` journaling. Pause/resume available on Dashboard and Settings.
- **Duplicate detection (`services/duplicates.py`, `gui/pages/duplicates.py`)**: Size pre-filter + chunked cancellable SHA-256 identification (strictly identify-only) with one-click Windows Explorer reveal.
- **v1.0.0 packaging (`resources/cinora.ico`, `cinora.spec`, `.github/workflows/release.yml`)**: Custom vector/ICO app icon, optional Windows user sign-in startup toggle, standalone `Cinora.exe` via PyInstaller, and automated Windows CI/release pipeline.

### Test results

| Where | Result |
|---|---|
| Windows 11 (Python 3.14.4, PySide6 6.12.1), Phases 1–6 (v1.0.0) | **142 passed, 0 failed** |

---

## 5. What is left

- Optional Inno Setup installer script if a setup wizard is desired alongside the standalone `Cinora.exe` GitHub Release.

## 6. Known limitations and technical debt

- Real file locks, junctions and OneDrive placeholder files are only simulated or untested.
- Recovery after a crash matches files by name and size, not by hash, so unclear cases are reported rather than guessed.
- Category icons inside tables/sidebar remain emoji; the application window and `.exe` use `resources/cinora.ico`.
- Performance targets (under 100 MB memory, near-zero idle CPU) have not been formally benchmarked.

---

## 7. How to set up, test and run

Run these in a terminal inside the `cinora` folder.

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
pytest
python main.py
```

If PowerShell blocks the `activate` step, use Command Prompt (`cmd`) instead.

Safe preview of any test folder (never moves files):

```
python scripts/dry_run.py C:\path\to\test-folder
```

### Rules for developing safely

- Tests use temporary folders only and must never touch the real Downloads folder.
- Use a scratch folder with copied files for any manual move test.
- Do not claim a feature works until it has been run and tested.
- Keep this document and `docs/SAFETY.md` in line with the code.
