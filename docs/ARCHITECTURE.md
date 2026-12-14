# Architecture (v1.0.0)

Layers: `gui` -> `workers` -> `services` -> `core` (+ `database` / `utils`). The GUI never touches the filesystem directly.

| Module | Responsibility |
|---|---|
| `core/categories.py` | Default categories; `CategoryRegistry` (add/rename/remove, extension assignment, JSON round-trip). Folder name == category name. |
| `core/rules.py` | `SortRule` (extension / name-contains / glob), evaluated in list order before defaults. |
| `core/classifier.py` | `Classifier`: rules, then extension mapping, else `Others`. Name-based only. |
| `core/validator.py` | Safe folder names, temp-download detection, link/reparse/hidden checks. |
| `core/file_scanner.py` | Top-level scan producing eligible files plus reported skips. |
| `core/file_operations.py` | `move_file`, `unique_destination`; verified cross-volume copy. |
| `services/organizer.py` | `build_plan` (preview/dry-run), `execute_plan`, `MovementObserver` hook for the journal. |
| `services/config_store.py` | JSON persistence for `CategoryRegistry` and `SortRule` lists with corrupt-file quarantine. |
| `services/history_manager.py` | `JournalObserver` (writes PENDING before / outcome after each move), session start/finish, history queries. |
| `services/undo_manager.py` | Undo one movement or a whole session (newest first); conflicts reported, resolution is RENAME or SKIP only. |
| `services/recovery.py` | Startup reconciliation of PENDING / UNDO_PENDING entries and RUNNING sessions. |
| `services/statistics.py` | Folder totals, loose vs. organised counts, and category distribution for the Dashboard. |
| `services/watcher.py` | `FolderWatcher` using `watchdog` with stability checks and automatic session journaling. |
| `services/duplicates.py` | Identify-only size + SHA-256 duplicate detector. |
| `database/connection.py` | Connections (WAL, FULL sync, foreign keys), `transaction()`, integrity check, backups, `open_database` (quarantines corrupt file, restores newest healthy backup). |
| `database/schema.py` | Versioned migrations via `PRAGMA user_version`; refuses databases from newer versions. |
| `database/repositories.py` | `OperationRepository`, `MovementRepository` (compare-and-set state machine), `SettingsRepository`. Parameterised SQL only. |
| `workers/*` | `TaskRunner`, `Worker` subclasses (`StatsWorker`, `ScanPlanWorker`, `OrganizeWorker`, `UndoMovementWorker`, `UndoSessionWorker`, `DuplicateScanWorker`), and `MonitorController`. |
| `gui/*` | `MainWindow` (with animated page transitions), `theme.py` (`auto`/`light`/`dark`), `widgets/` (`Sidebar`, `Card`, `StatCard`, `CategoryChart`), `dialogs/` (`ConflictDialog`), and `pages/` (`DashboardPage`, `OrganiserPage`, `DuplicatesPage`, `HistoryPage`, `SettingsPage`). |
| `utils/*` | `%LOCALAPPDATA%\Cinora` layout (`paths.py`), Windows Downloads folder lookup (`windows.py`), SHA-256 (`hashing.py`), formatting, rotating file logging. |

Data flow: `scan -> classify -> plan (preview, exclusions) -> confirm -> execute (worker thread: observer.before_move -> move_file -> observer.after_move)`.

## Database & Config Storage
- SQLite (`%LOCALAPPDATA%\Cinora\database\cinora.db`):
  - `operations(id, started_at, completed_at, mode, status)`; modes `MANUAL` / `AUTOMATIC`; statuses `RUNNING`, `COMPLETED`, `PARTIAL`, `FAILED`, `CANCELLED`, `INTERRUPTED`.
  - `file_movements(id, operation_id, original_path, destination_path, original_name, final_name, file_size, status, error, restored_path, timestamp, updated_at)`.
  - `settings(key, value)` (`theme`, `downloads_dir`, `verify_hash`).
- JSON configs (`%LOCALAPPDATA%\Cinora\config\`):
  - `categories.json`: custom categories and extension mappings.
  - `rules.json`: ordered custom sorting rules.
- Movement states: `PENDING -> COMPLETED | FAILED`, `COMPLETED -> UNDO_PENDING`, `UNDO_PENDING -> UNDONE | COMPLETED | FAILED`. `FAILED` and `UNDONE` are terminal.

## Threading Rule
`AppContext.conn` is strictly owned by the GUI thread. Background workers open a short-lived connection via `connect(db_path)` (or `AppContext.open_worker_connection()`) and close it in a `finally` block before returning.

## Design decisions
- **Scan is top-level only.** Recursing would risk reorganising user folders and Cinora's own category folders.
- **Conflicts are re-resolved at move time**; the preview is advisory, the mover is the authority.
- **No un-journaled moves:** if `before_move` raises, the file is not moved.
