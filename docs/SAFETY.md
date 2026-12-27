# Safety Guarantees (v2.0.0)

1. **No deletion of user data.** The only deletions are of the source after a verified cross-volume copy, or of Cinora's own `.cinora-partial-*` staging / rollback copy. Duplicate detection is strictly identify-only.
2. **No overwrites.** Same-volume: Windows `os.rename` (refuses existing targets); POSIX: hard link + unlink (atomic, refuses existing). Conflicts become `name (1).ext`, `(2)`...
3. **Cross-volume verified move:** copy to `.cinora-partial-<id>` while computing source SHA-256 -> size check -> source-unchanged check (`st_size`, `st_mtime_ns`) -> verify written partial file SHA-256 against source digest -> rename to final unique name -> unlink source. Any failure leaves the source intact and removes the partial copy. If the source cannot be unlinked, the verified copy is rolled back.
4. **Verified success:** `COMPLETED` is recorded only after destination exists with the right size and the source is gone.
5. **Links and special files refused** (symlinks, junctions/reparse points, directories). Cloud-placeholder files that are reparse points are skipped conservatively.
6. **Incomplete downloads & stability checks:** temporary extensions (`.crdownload`, `.part`, `.tmp`, etc.) are always skipped. Automatic folder monitoring (`services/watcher.py`) additionally requires multiple consecutive unchanged `(size, mtime_ns)` ticks before moving any new file.
7. **Dry-run** touches nothing—not even folder creation.

## Duplicate Detection Safeguards
- Groups files by exact size, uses a read-only head+tail SHA-256 pre-filter for files `>128 KB`, and confirms every duplicate group with full chunked SHA-256.
- Strictly **identify-only**: provides Explorer reveal (`Open/Show File`) and never moves, renames, or deletes files.
- Skips symlinks, reparse points, hidden/system files, ignored shell files, and incomplete downloads.

## Journal & Startup Recovery
- Every move is written to SQLite as `PENDING` and committed **before** the file is touched. If the journal write fails, the file is not moved.
- The outcome (`COMPLETED`/`FAILED`) is written after verification. A crash in between leaves `PENDING`.
- Startup recovery (`recover_incomplete`) inspects the disk and records the truth. It **never moves, copies or deletes files** and never repeats an operation:
  - source still present -> `FAILED` ("original still in place"), warning if a same-size file exists at the destination;
  - source gone and exactly one matching file at the destination (including `name (n).ext` variants) -> `COMPLETED`;
  - source gone and zero or several candidates -> `FAILED` with "outcome unknown", never a guess;
  - interrupted undo -> back to `COMPLETED`, or `UNDONE` if the restored file is found; files in both places are left alone and flagged;
  - sessions left `RUNNING` become `INTERRUPTED`.
- Leftover `.cinora-partial-*` files are reported (deduplicated per folder), never deleted.

## Undo
- Only `COMPLETED` movements can be undone. The file must still exist at its recorded location, be a regular file, and match its recorded size; otherwise undo refuses and changes nothing.
- If the original location is occupied, undo returns `CONFLICT` and does nothing. The caller may choose `RENAME` (`name (1).ext`) or `SKIP`. There is no overwrite option.
- The original folder is recreated if missing. Category folders are never deleted, even when empty.
- Undo is journaled (`UNDO_PENDING`) so an interrupted undo is recoverable.

## Database & Installer Safety
- Parameterised SQL only, foreign keys ON, WAL mode, `PRAGMA synchronous=FULL`, integrity check at open, backup before migration and at exit, and corrupt databases are renamed (`*.corrupt-<time>`), never deleted.
- A locked database or one from a newer Cinora version is left untouched.
- Uninstalling Cinora via the Inno Setup uninstaller **preserves `%LOCALAPPDATA%\Cinora`** by default (optional confirmation prompt defaults to **No**).

## Known Limitations
- Recovery of an ambiguous move relies on file names and sizes, not hashes, so it reports uncertainty rather than guessing.
- Real OS-level file locks, NTFS junctions, and OneDrive placeholder stubs are handled conservatively rather than force-processed.
