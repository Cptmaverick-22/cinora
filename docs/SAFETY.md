# Safety (as implemented through Phase 2)

1. **No deletion of user data.** The only deletion is of the source after a verified copy, or of Cinora's own partial/rollback copy.
2. **No overwrites.** Same-volume: Windows `os.rename` (refuses existing targets); POSIX: hard link + unlink (atomic, refuses existing). Conflicts become `name (1).ext`, `(2)`...
3. **Cross-volume:** copy to `.cinora-partial-<id>` -> size check -> source-unchanged check -> SHA-256 compare -> rename to final unique name -> delete source. Any failure leaves the source intact and removes the partial copy. If the source cannot be deleted, the copy is rolled back.
4. **Verified success:** `COMPLETED` only after destination exists with the right size and the source is gone.
5. **Links and special files refused** (symlinks, junctions/reparse points, directories). Cloud-placeholder files that are reparse points are skipped (conservative).
6. **Incomplete downloads** are skipped by extension; real stability checking arrives with monitoring (Phase 4).
7. **Dry-run** touches nothing, not even folder creation.

## Journal and recovery
- Every move is written to SQLite as `PENDING` and committed **before** the file is touched. If the journal write fails, the file is not moved.
- The outcome (`COMPLETED`/`FAILED`) is written after verification. A crash in between leaves `PENDING`.
- Startup recovery (`recover_incomplete`) inspects the disk and records the truth. It **never moves, copies or deletes files** and never repeats an operation:
  - source still present -> `FAILED` ("original still in place"), with a warning if a same-size file exists at the destination;
  - source gone and exactly one matching file at the destination (including `name (n).ext` variants) -> `COMPLETED`;
  - source gone and zero or several candidates -> `FAILED` with "outcome unknown", never a guess;
  - interrupted undo -> back to `COMPLETED`, or `UNDONE` if the restored file is found; files in both places are left alone and flagged;
  - sessions left `RUNNING` become `INTERRUPTED`.
- Leftover `.cinora-partial-*` files are reported, not deleted.

## Undo
- Only `COMPLETED` movements can be undone. The file must still exist at its recorded location, be a regular file, and have its recorded size; otherwise undo refuses and changes nothing.
- If the original location is occupied, undo returns `CONFLICT` and does nothing. The caller may choose RENAME (`name (1).ext`) or SKIP. There is no overwrite option.
- The original folder is recreated if missing. Category folders are never deleted, even when empty.
- Undo is journaled (`UNDO_PENDING`) so an interrupted undo is recoverable.

## Database safety
Parameterised queries, foreign keys, WAL with full sync, integrity check at open, a backup before any migration, and corrupt databases are renamed (`*.corrupt-<time>`), never deleted. A locked database or one from a newer Cinora is left untouched.

## Known limitations
- Recovery of an ambiguous move relies on file names and sizes, not hashes, so it reports uncertainty rather than guessing.
- Duplicate-detection safeguards arrive in Phase 5; real download-stability checking in Phase 4.
