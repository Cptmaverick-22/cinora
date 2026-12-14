import logging
import os
import re
import sys
from pathlib import Path

import pytest

from cinora.core.categories import CategoryRegistry
from cinora.core.classifier import Classifier
from cinora.core.file_scanner import ScanError
from cinora.services.statistics import compute_stats
from cinora.utils import windows
from cinora.utils.formatting import format_local_time, format_size
from cinora.utils.logging import setup_logging
from conftest import make_file


@pytest.mark.parametrize("value,expected", [
    (0, "0 B"), (1, "1 B"), (1023, "1023 B"), (1024, "1.0 KB"), (1536, "1.5 KB"),
    (5 * 1024**2, "5.0 MB"), (2 * 1024**3, "2.0 GB"), (3 * 1024**4, "3.0 TB"), (-5, "0 B"),
])
def test_format_size(value, expected):
    assert format_size(value) == expected


def test_format_local_time_shape():
    assert re.fullmatch(r"\d{2} \w{3} 2026, \d{2}:\d{2}", format_local_time("2026-06-15T12:00:00+00:00"))


def test_stats_counts_loose_and_organised_files(tmp_path, classifier):
    make_file(tmp_path / "loose.pdf", b"12345")
    make_file(tmp_path / "pic.png", b"123")
    make_file(tmp_path / "movie.mp4.crdownload", b"xx")  # incomplete: not counted
    make_file(tmp_path / "Documents" / "old.pdf", b"1234567890")
    make_file(tmp_path / "Documents" / "old2.docx", b"12")
    make_file(tmp_path / "Random folder" / "ignored.txt", b"zzz")  # not a category folder
    stats = compute_stats(tmp_path, classifier)
    assert (stats.loose_files, stats.loose_bytes) == (2, 8)
    assert (stats.organised_files, stats.organised_bytes) == (2, 12)
    assert (stats.total_files, stats.total_bytes) == (4, 20)
    assert stats.categories["Documents"].count == 3 and stats.categories["Documents"].size == 17
    assert stats.categories["Images"].count == 1


def test_stats_empty_and_missing_folder(tmp_path, classifier):
    stats = compute_stats(tmp_path, classifier)
    assert stats.total_files == 0 and all(c.count == 0 for c in stats.categories.values())
    with pytest.raises(ScanError):
        compute_stats(tmp_path / "nope", classifier)


def test_stats_does_not_follow_linked_category_folder(tmp_path, classifier):
    outside = tmp_path / "outside"
    make_file(outside / "secret.pdf", b"1")
    root = tmp_path / "dl"
    root.mkdir()
    try:
        os.symlink(outside, root / "Documents")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    assert compute_stats(root, classifier).total_files == 0


def test_stats_cancel_returns_partial_without_error(tmp_path, classifier):
    make_file(tmp_path / "a.pdf")
    assert compute_stats(tmp_path, classifier, cancel=lambda: True).loose_files == 0


def test_downloads_dir_fallback_off_windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert windows.get_downloads_dir() == Path.home() / "Downloads"


def test_downloads_dir_uses_known_folder_on_windows(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(windows, "_known_folder_downloads", lambda: tmp_path / "Moved Downloads")
    assert windows.get_downloads_dir() == tmp_path / "Moved Downloads"


def test_downloads_dir_falls_back_if_windows_api_fails(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")

    def boom():
        raise OSError("api failed")

    monkeypatch.setattr(windows, "_known_folder_downloads", boom)
    assert windows.get_downloads_dir() == Path.home() / "Downloads"


def test_setup_logging_writes_and_is_repeatable(tmp_path):
    log_file = tmp_path / "logs" / "cinora.log"
    setup_logging(log_file)
    setup_logging(log_file)
    marked = [h for h in logging.getLogger().handlers if getattr(h, "_cinora_file_handler", False)]
    assert len(marked) == 1
    logging.getLogger("cinora.test").info("hello log")
    marked[0].flush()
    assert "hello log" in log_file.read_text(encoding="utf-8")
    logging.getLogger().removeHandler(marked[0])
    marked[0].close()


def test_windows_startup_registry_helpers(monkeypatch):
    import sys
    import types

    from cinora.utils import windows

    store = {}

    class FakeKey:
        def __enter__(self): return self
        def __exit__(self, *args): return False

    fake_winreg = types.SimpleNamespace(
        HKEY_CURRENT_USER="HKCU",
        KEY_READ=1,
        REG_SZ=1,
        OpenKey=lambda *_a: FakeKey(),
        CreateKey=lambda *_a: FakeKey(),
        QueryValueEx=lambda _k, name: (store[name], 1) if name in store else (_ for _ in ()).throw(FileNotFoundError()),
        SetValueEx=lambda _k, name, _r, _t, val: store.__setitem__(name, val),
        DeleteValue=lambda _k, name: store.pop(name),
    )
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "winreg", fake_winreg)

    assert windows.is_startup_enabled("CinoraTest") is False
    windows.set_startup_enabled(True, command='"C:\\Cinora.exe"', app_name="CinoraTest")
    assert windows.is_startup_enabled("CinoraTest") is True
    windows.set_startup_enabled(False, app_name="CinoraTest")
    assert windows.is_startup_enabled("CinoraTest") is False