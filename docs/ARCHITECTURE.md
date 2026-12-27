# Architecture (v2.1.0)

Layers: `gui` -> `workers` -> `services` -> `core` (+ `database` / `utils`). The GUI never mutates user files directly.

| Module | Responsibility |
|---|---|
| `core/categories.py` | Default categories; `CategoryRegistry` with O(1) `_ext_map` reverse index (add/rename/remove, extension assignment, JSON round-trip). |
| `core/rules.py` | `SortRule` (extension / name-contains / glob), evaluated in priority list order before defaults. |
| `core/classifier.py` | `Classifier`: pre-compiled normalized rules, then O(1) extension lookup, else `Others`. Name-based only. |
| `core/validator.py` | Safe folder names, temp-download detection, link/reparse/hidden checks. |
| `core/file_scanner.py` | Top-level scan producing eligible files plus reported skips. |
| `core/file_operations.py` | `move_file`, `unique_destination`; 2-pass cross-volume copy-and-hash verification. |
| `services/organizer.py` | `build_plan` (caches directory status & `normcase` entry sets for O(N) conflict detection), `execute_plan`, `MovementObserver` hook. |
| `services/config_store.py` | Atomic JSON persistence for `CategoryRegistry` and `SortRule` lists with corrupt-file quarantine. |
| `services/history_manager.py` | `JournalObserver` (`PENDING` before / outcome after each move), session lifecycle, batched `list_sessions()` queries. |
| `services/undo_manager.py` | Undo one movement or a whole session (newest first); conflict resolution is `RENAME` or `SKIP` only. |
| `services/recovery.py` | Startup reconciliation of `PENDING` / `UNDO_PENDING` entries and `RUNNING` sessions with cached partial-file directory scans. |
| `services/statistics.py` | Folder totals, loose vs. organised counts (skipping `.cinora-partial-*`), and category distribution. |
| `services/watcher.py` | `FolderWatcher` using `watchdog` with cached resolved root, thread-safe events, and multi-tick stability checks. |
| `services/duplicates.py` | Identify-only 3-stage pipeline: size grouping -> head/tail partial hash (`>128 KB`) -> full chunked SHA-256 with throttled progress signals. |
| `services/updater.py` | Offline-first GitHub Releases updater (stdlib HTTPS + host allowlist). Detects both newer versions and modified/rebuilt assets on the same version tag via SHA-256, `asset.id`, `asset.updated_at`, `asset.size`, `release.id`, and stamped `build_info.json`; promotes pending fingerprints on restart and verifies downloaded installers before launching `/CLOSEAPPLICATIONS`. |
| `database/connection.py` | Connections (WAL check, `synchronous=FULL`, foreign keys, `temp_store=MEMORY`, 4 MB cache), `transaction()`, integrity check, backups, corruption recovery. |
| `database/schema.py` | Versioned migrations via `PRAGMA user_version`; refuses databases from newer versions. |
| `database/repositories.py` | `OperationRepository`, `MovementRepository` (compare-and-set state machine + batched `counts_for_operations`), `SettingsRepository`. Parameterised SQL only. |
| `workers/*` | `TaskRunner`, `Worker` subclasses (`StatsWorker`, `ScanPlanWorker`, `OrganizeWorker`, `UndoMovementWorker`, `UndoSessionWorker`, `DuplicateScanWorker`), and `MonitorController`. |
| `gui/icons.py` | Cached theme-aware HiDPI vector SVG icon library + brand logo rendering. |
| `gui/theme.py` | Light/Dark semantic design tokens and unified stylesheet. |
| `gui/widgets/*` | `animations.py` (`NumberAnimator`, `ToastBanner`), `animated_stack.py` (`AnimatedStackedWidget`), `loading.py` (`ShimmerSkeleton`, `SpinnerWidget`, `SmoothProgressBar`), `badges.py` (`StatusBadge`, `ToggleSwitch`), `empty_state.py`, `sidebar.py`, `stat_card.py` (painted `Card`), `category_chart.py`. |
| `gui/pages/*` | `DashboardPage` (dirty-flag cached refresh), `OrganiserPage` (live filter), `DuplicatesPage` (KPI strip), `HistoryPage` (dirty-flag cached refresh), `SettingsPage` (rule priority reorder, About & Data card). |
| `gui/main_window.py` | Navigation shell, animated transitions, Win11 DWM titlebar theme sync, live OS color-scheme listener. |
| `app.py` | `--version` / `--smoke-test` CLI modes, Windows `AppUserModelID`, single-instance named mutex, DB startup/recovery, exit backup. |
| `utils/*` | `%LOCALAPPDATA%\Cinora` layout, Windows Downloads KnownFolder & Startup Run key helpers, chunked SHA-256, formatting, rotating logging. |

## Packaging, Installer & CI/CD
- `cinora.spec` excludes unused Qt modules/stdlib packages and defaults to **`onedir`** (`dist/Cinora/Cinora.exe`) for instant launch and clean Inno Setup bundling.
- `installer/cinora.iss` builds `dist/installer/Cinora-Setup-v<version>.exe` (per-user by default, `lzma2/ultra64`, `AppMutex` matching `app.py`, Start Menu + optional Desktop shortcut, clean uninstall preserving user data by default).
- `.github/workflows/ci.yml` runs fast `pytest` on pushes/PRs to `main` (`paths-ignore`, `concurrency`, `timeout-minutes: 10`, zero artifacts).
- `.github/workflows/release.yml` runs only on `v*` tags (and manual `workflow_dispatch` with `retention-days: 1`), verifies tag == `pyproject.toml`, publishes **only `Cinora-Setup-v<version>.exe`** to GitHub Releases with curated notes from `CHANGELOG.md` and SHA-256 checksum (0 MB Actions artifact quota on releases).

## Threading Rule
`AppContext.conn` is strictly owned by the GUI thread. Background workers open a dedicated connection via `connect(db_path)` and close it in a `finally` block before returning.

## Design Decisions
- **Scan is top-level only.** Recursing would risk reorganising user folders and Cinora's own category folders.
- **Conflicts are re-resolved at move time**; the preview is advisory, the mover is the authority.
- **No un-journaled moves:** if `before_move` raises, the file is not moved.
- **No `QGraphicsDropShadowEffect` on heavy containers:** `Card` paints subtle rounded elevation directly so animations and scrolling stay smooth.
