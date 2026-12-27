# Changelog

## [v2.0.0] — 2026-12-27

### Installable Windows App (`setup.exe`)
- Official releases now ship **`Cinora-Setup-v2.0.0.exe`** (Inno Setup 6 wizard, `lzma2/ultra64`).
- Installs per-user by default (no admin UAC prompt required) or optionally for all users.
- Creates a Start Menu shortcut and optional Desktop shortcut, registers a Windows `AppUserModelID` for crisp taskbar grouping, and embeds Windows PE version metadata.
- Uses a fast-launching `onedir` bundle (no temp-folder extraction on every launch — **30% faster cold start**).
- Includes a Windows named-mutex single-instance guard so relaunching focuses the existing window.
- Clean uninstaller removes the optional Windows Startup entry and preserves `%LOCALAPPDATA%\Cinora` history by default (confirmation defaults to **No**).

### Complete UI Overhaul, Animations & Loading States
- **50 crisp HiDPI vector SVG icons** replacing all emoji icons across navigation, categories, dialogs, and buttons.
- **Refined Light & Dark themes** with semantic colors, `Segoe UI Variable` typography, and **Windows 11 DWM immersive dark titlebar sync**.
- **Smooth motion & transitions**: animated sliding sidebar active pill, interruptible cross-fade + directional slide page transitions (`AnimatedStackedWidget`), KPI numeric count-ups, staggered category chart bars, animated `ToastBanner` notifications, pulsing `StatusBadge` live monitoring pill, and Windows 11-style `ToggleSwitch` controls.
- **Smooth loading states**: visibility-gated 60 FPS `ShimmerSkeleton` placeholders (`kpi`, `chart`, `table`, `rows`), rotating vector arc `SpinnerWidget`, and interpolated determinate / shimmer indeterminate `SmoothProgressBar`.
- **New UX controls**: live search/filter on Organiser preview, KPI summary strip on Duplicates, structured session/activity rows on Dashboard and History, rule priority Up/Down reorder and extension Unassign on Settings, About/Data Folder/View Log card, and polished empty states with primary CTAs.

### Full-Stack Performance & Quota Optimizations
- Switched runtime dependency to `PySide6-Essentials` and excluded unused heavy Qt/stdlib modules from PyInstaller.
- **O(1)** `CategoryRegistry` extension reverse index and pre-compiled normalized `Classifier` rules.
- **2-pass cross-volume copy-and-hash** verification (down from 3 disk passes) with identical safety guarantees.
- Cached folder checks & `os.path.normcase` entry sets in `build_plan()` (`O(N²)` → `O(N)` conflict detection; **24.5 ms** for 500 colliding files).
- Head+tail partial SHA-256 pre-hash (`>128 KB`) in duplicate detection (**15.24 ms** for two 8 MB tail-mismatching files) with throttled progress signals.
- Eliminated the **1+50 N+1 SQLite query** in `HistoryManager.list_sessions()` via a single batched query, avoided redundant `PRAGMA journal_mode=WAL` write locks on worker connections, cached `FolderWatcher` resolved root, deduplicated startup recovery partial scans, and replaced `QGraphicsDropShadowEffect` with lightweight painted elevation cards.
- Split GitHub Actions into fast test-only `ci.yml` and tag-only `release.yml` (0 MB artifact quota on releases, 1-day max retention on manual dispatch builds, concurrency cancellation, `paths-ignore`, and tag/version verification).

### Safety Guarantees (Unchanged)
- Zero silent overwrites (`name (1).ext` conflict naming), zero deletion of user files, top-level scanning only, symlink/junction/reparse refusal, journal-first `PENDING` commits before disk writes, `PRAGMA synchronous=FULL`, and identify-only duplicate detection.

---

## [v1.0.0] — 2026-12-14
- Initial release with core organiser engine, SQLite journal, crash recovery, undo, automatic folder monitoring, SHA-256 duplicate detection, PySide6 UI, and standalone executable.
