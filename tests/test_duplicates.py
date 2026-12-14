"""Tests for Phase 5 identify-only duplicate detection."""
from __future__ import annotations

from cinora.services.duplicates import find_duplicates
from tests.conftest import make_file


def test_find_duplicates_groups_by_size_then_hash_and_keeps_all_files(tmp_path):
    root = tmp_path / "downloads"
    a1 = make_file(root / "report.pdf", b"identical-content-123")
    a2 = make_file(root / "Documents" / "report (1).pdf", b"identical-content-123")
    same_size_diff = make_file(root / "other.pdf", b"different-content-123")
    unique = make_file(root / "note.txt", b"short")
    temp = make_file(root / "partial.crdownload", b"identical-content-123")

    report = find_duplicates(root, include_subfolders=True)
    assert not report.cancelled
    assert len(report.groups) == 1
    group = report.groups[0]
    assert set(group.paths) == {a1, a2}
    assert group.wasted_bytes == len(b"identical-content-123")
    assert report.duplicate_file_count == 1

    # Strictly identify-only: every file remains untouched
    for p in (a1, a2, same_size_diff, unique, temp):
        assert p.exists()


def test_find_duplicates_can_exclude_subfolders_and_cancel(tmp_path):
    root = tmp_path / "downloads"
    make_file(root / "a.bin", b"abc123")
    make_file(root / "Documents" / "b.bin", b"abc123")

    top_only = find_duplicates(root, include_subfolders=False)
    assert top_only.groups == []

    cancelled = find_duplicates(root, cancel=lambda: True)
    assert cancelled.cancelled is True
    assert cancelled.groups == []
