"""Human-readable formatting helpers."""
from __future__ import annotations

from datetime import datetime

_UNITS = ("B", "KB", "MB", "GB", "TB")


def format_size(num_bytes: int) -> str:
    """1536 -> '1.5 KB'. Bytes are shown without decimals."""
    size = float(max(num_bytes, 0))
    for unit in _UNITS:
        if size < 1024 or unit == _UNITS[-1]:
            return f"{int(size)} B" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    raise AssertionError("unreachable")


def format_local_time(iso_utc: str) -> str:
    """Convert a stored UTC ISO timestamp to local time, e.g. '13 Dec 2026, 14:05'."""
    return datetime.fromisoformat(iso_utc).astimezone().strftime("%d %b %Y, %H:%M")