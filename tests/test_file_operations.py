import errno
import os

import pytest

from cinora.core import file_operations as fo
from cinora.core.file_operations import MoveStatus, move_file, unique_destination
from cinora.core.validator import PARTIAL_PREFIX
from conftest import make_file


def test_unique_destination_sequence(tmp_path):
    assert unique_destination(tmp_path, "report.pdf") == tmp_path / "report.pdf"
    make_file(tmp_path / "report.pdf")
    assert unique_destination(tmp_path, "report.pdf") == tmp_path / "report (1).pdf"
    make_file(tmp_path / "report (1).pdf")
    assert unique_destination(tmp_path, "report.pdf") == tmp_path / "report (2).pdf"


def test_unique_destination_edge_names(tmp_path):
    make_file(tmp_path / "a.tar.gz")
    make_file(tmp_path / "README")
    assert unique_destination(tmp_path, "a.tar.gz").name == "a (1).tar.gz"
    assert unique_destination(tmp_path, "README").name == "README (1)"


def test_unique_destination_treats_dangling_symlink_as_taken(tmp_path):
    try:
        os.symlink(tmp_path / "missing", tmp_path / "x.txt")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    assert unique_destination(tmp_path, "x.txt").name == "x (1).txt"


def test_simple_move(tmp_path):
    src = make_file(tmp_path / "a.txt", b"hello")
    res = move_file(src, tmp_path / "Documents")
    assert res.status is MoveStatus.COMPLETED and res.method == "rename"
    assert not src.exists()
    assert (tmp_path / "Documents" / "a.txt").read_bytes() == b"hello"
    assert res.size == 5 and not res.renamed


def test_conflict_never_overwrites(tmp_path):
    dest = tmp_path / "Documents"
    make_file(dest / "a.txt", b"EXISTING")
    src = make_file(tmp_path / "a.txt", b"NEW")
    res = move_file(src, dest)
    assert res.succeeded and res.renamed
    assert res.destination == dest / "a (1).txt"
    assert (dest / "a.txt").read_bytes() == b"EXISTING"
    assert (dest / "a (1).txt").read_bytes() == b"NEW"


def test_dry_run_changes_nothing_not_even_folders(tmp_path):
    src = make_file(tmp_path / "a.txt")
    before = sorted(p.name for p in tmp_path.iterdir())
    res = move_file(src, tmp_path / "Documents", dry_run=True)
    assert res.status is MoveStatus.DRY_RUN
    assert res.destination == tmp_path / "Documents" / "a.txt"
    assert sorted(p.name for p in tmp_path.iterdir()) == before


def test_missing_destination_folder_is_created(tmp_path):
    src = make_file(tmp_path / "a.txt")
    assert move_file(src, tmp_path / "deep" / "er" / "Docs").succeeded


def test_missing_source_fails_cleanly(tmp_path):
    res = move_file(tmp_path / "gone.txt", tmp_path / "Docs")
    assert res.status is MoveStatus.FAILED and "no longer exists" in res.error


def test_symlink_source_refused(tmp_path):
    target = make_file(tmp_path / "real.txt")
    link = tmp_path / "link.txt"
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    res = move_file(link, tmp_path / "Docs")
    assert res.status is MoveStatus.FAILED
    assert link.is_symlink() and target.exists()


def test_directory_source_refused(tmp_path):
    d = tmp_path / "folder"
    d.mkdir()
    assert move_file(d, tmp_path / "Docs").status is MoveStatus.FAILED and d.exists()


def test_destination_occupied_by_file_fails_and_preserves_source(tmp_path):
    src = make_file(tmp_path / "a.txt")
    make_file(tmp_path / "Documents", b"i am a file")
    res = move_file(src, tmp_path / "Documents")
    assert res.status is MoveStatus.FAILED and src.exists()


def test_same_folder_is_skipped(tmp_path):
    src = make_file(tmp_path / "a.txt")
    assert move_file(src, tmp_path).status is MoveStatus.SKIPPED and src.exists()


def test_permission_error_preserves_source(tmp_path, monkeypatch):
    src = make_file(tmp_path / "locked.txt", b"x")

    def locked(*a, **k):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(fo, "_rename_no_overwrite", locked)
    res = move_file(src, tmp_path / "Docs")
    assert res.status is MoveStatus.FAILED and "in use" in res.error
    assert src.read_bytes() == b"x"


def test_unicode_spaces_and_special_names(tmp_path):
    name = "my résumé (v2) #final 日本語.pdf"
    src = make_file(tmp_path / name, b"u")
    res = move_file(src, tmp_path / "Documents")
    assert res.succeeded and (tmp_path / "Documents" / name).exists()


def test_large_file_move_and_copy_fallback(tmp_path, monkeypatch):
    src = tmp_path / "big.bin"
    block = os.urandom(1024 * 1024)
    with open(src, "wb") as h:
        for _ in range(24):
            h.write(block)
    expected = src.stat().st_size
    force_cross_volume(monkeypatch)
    res = move_file(src, tmp_path / "Other")
    assert res.succeeded and res.method == "copy" and res.size == expected
    assert not src.exists() and res.destination.stat().st_size == expected


def force_cross_volume(monkeypatch):
    real = fo._rename_no_overwrite

    def fake(src, dst):
        if PARTIAL_PREFIX in src.name:
            return real(src, dst)  # same-directory finalisation is a normal rename
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr(fo, "_rename_no_overwrite", fake)


def test_cross_volume_copy_success_and_conflict(tmp_path, monkeypatch):
    force_cross_volume(monkeypatch)
    dest = tmp_path / "D"
    make_file(dest / "a.txt", b"EXISTING")
    src = make_file(tmp_path / "a.txt", b"NEW")
    res = move_file(src, dest)
    assert res.succeeded and res.method == "copy" and res.renamed
    assert (dest / "a.txt").read_bytes() == b"EXISTING"
    assert (dest / "a (1).txt").read_bytes() == b"NEW"
    assert not src.exists()
    assert not [p for p in dest.iterdir() if p.name.startswith(PARTIAL_PREFIX)]


def test_cross_volume_hash_mismatch_preserves_source(tmp_path, monkeypatch):
    force_cross_volume(monkeypatch)
    src = make_file(tmp_path / "a.txt", b"original")
    real_copy_hash = fo._copy_and_sha256

    def copy_with_digest(s, d, *a, **k):
        real_copy_hash(s, d, *a, **k)
        return "hash-A"

    monkeypatch.setattr(fo, "_copy_and_sha256", copy_with_digest)
    monkeypatch.setattr(fo, "sha256_file", lambda _p: "hash-B")
    res = move_file(src, tmp_path / "D")
    assert res.status is MoveStatus.FAILED and "checksum" in res.error
    assert src.read_bytes() == b"original"
    assert list((tmp_path / "D").iterdir()) == []


def test_cross_volume_size_mismatch_preserves_source(tmp_path, monkeypatch):
    force_cross_volume(monkeypatch)
    src = make_file(tmp_path / "a.txt", b"original")

    def short_copy(s, d, *a, **k):
        make_file(d, b"orig")  # truncated copy
        return "fake-digest"

    monkeypatch.setattr(fo, "_copy_and_sha256", short_copy)
    res = move_file(src, tmp_path / "D")
    assert res.status is MoveStatus.FAILED and src.read_bytes() == b"original"
    assert list((tmp_path / "D").iterdir()) == []


def test_cross_volume_copy_interrupted_cleans_partial(tmp_path, monkeypatch):
    force_cross_volume(monkeypatch)
    src = make_file(tmp_path / "a.txt", b"original")

    def broken_copy(s, d, *a, **k):
        make_file(d, b"ori")
        raise OSError(errno.EIO, "disk error")

    monkeypatch.setattr(fo, "_copy_and_sha256", broken_copy)
    res = move_file(src, tmp_path / "D")
    assert res.status is MoveStatus.FAILED and src.exists()
    assert list((tmp_path / "D").iterdir()) == []


def test_cross_volume_source_delete_failure_rolls_back_copy(tmp_path, monkeypatch):
    force_cross_volume(monkeypatch)
    src = make_file(tmp_path / "a.txt", b"original")
    real_unlink = os.unlink

    def unlink(p, *a, **k):
        if os.fspath(p) == os.fspath(src):
            raise PermissionError(13, "in use")
        return real_unlink(p, *a, **k)

    monkeypatch.setattr(fo.os, "unlink", unlink)
    res = move_file(src, tmp_path / "D")
    assert res.status is MoveStatus.FAILED and src.read_bytes() == b"original"
    assert list((tmp_path / "D").iterdir()) == []


def test_cross_volume_source_modified_during_copy_rejected(tmp_path, monkeypatch):
    force_cross_volume(monkeypatch)
    src = make_file(tmp_path / "a.txt", b"original")
    real_copy = fo._copy_and_sha256

    def copy_then_modify(s, d, *a, **k):
        digest = real_copy(s, d, *a, **k)
        src.write_bytes(b"original but longer now")
        return digest

    monkeypatch.setattr(fo, "_copy_and_sha256", copy_then_modify)
    res = move_file(src, tmp_path / "D")
    assert res.status is MoveStatus.FAILED and src.exists()
