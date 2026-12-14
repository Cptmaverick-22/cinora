"""Validation helpers: safe names, temporary files and link detection."""
from __future__ import annotations

import os
import stat
from pathlib import Path

#: Extensions written by browsers/download managers while a download is active.
TEMP_EXTENSIONS: frozenset[str] = frozenset(
    {"crdownload", "part", "partial", "tmp", "temp", "download", "opdownload",
     "!ut", "bc!", "aria2"}
)
#: Prefix of the temporary files Cinora itself creates during verified copies.
PARTIAL_PREFIX = ".cinora-partial-"
#: Shell housekeeping files that must never be organised.
IGNORED_NAMES: frozenset[str] = frozenset({"desktop.ini", "thumbs.db"})

FILE_ATTRIBUTE_HIDDEN = 0x2
FILE_ATTRIBUTE_SYSTEM = 0x4
FILE_ATTRIBUTE_REPARSE_POINT = 0x400

_INVALID_CHARS = set('<>:"/\\|?*') | {chr(i) for i in range(32)}
_RESERVED_NAMES = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{i}" for i in range(1, 10)}
    | {f"lpt{i}" for i in range(1, 10)}
)


class InvalidNameError(ValueError):
    """Raised when a folder or file name is not safe on Windows."""


def validate_folder_name(name: str) -> str:
    """Return ``name`` stripped, or raise ``InvalidNameError`` if unsafe."""
    cleaned = name.strip()
    if not cleaned:
        raise InvalidNameError("Name cannot be empty.")
    if cleaned in {".", ".."} or cleaned.endswith("."):
        raise InvalidNameError("Name cannot be '.', '..' or end with a dot.")
    bad = sorted(c for c in set(cleaned) if c in _INVALID_CHARS)
    if bad:
        raise InvalidNameError("Name contains invalid characters.")
    if cleaned.split(".")[0].lower() in _RESERVED_NAMES:
        raise InvalidNameError(f"'{cleaned}' is a reserved Windows name.")
    if len(cleaned) > 100:
        raise InvalidNameError("Name is too long.")
    return cleaned


def is_temporary_download(filename: str) -> bool:
    """True for in-progress download files and Cinora's own partial copies."""
    lowered = filename.lower()
    if lowered.startswith(PARTIAL_PREFIX):
        return True
    suffix = Path(lowered).suffix
    return bool(suffix) and suffix[1:] in TEMP_EXTENSIONS


def is_ignored_name(filename: str) -> bool:
    """True for shell housekeeping files such as desktop.ini."""
    return filename.lower() in IGNORED_NAMES


def file_attributes(st: os.stat_result) -> int:
    """Windows file attribute bits (0 on platforms that do not provide them)."""
    return getattr(st, "st_file_attributes", 0)


def is_hidden_or_system(st: os.stat_result) -> bool:
    """True if the Windows hidden or system attribute is set."""
    return bool(file_attributes(st) & (FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM))


def is_link_or_reparse(st: os.stat_result) -> bool:
    """True for symlinks and any Windows reparse point (junctions, cloud stubs)."""
    return stat.S_ISLNK(st.st_mode) or bool(
        file_attributes(st) & FILE_ATTRIBUTE_REPARSE_POINT
    )


def is_regular_file(st: os.stat_result) -> bool:
    """True for a plain file that is not a link or reparse point."""
    return stat.S_ISREG(st.st_mode) and not is_link_or_reparse(st)
