"""Windows integration: Downloads known folder and optional startup entry."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from cinora.config import APP_NAME

log = logging.getLogger(__name__)

_RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _known_folder_downloads() -> Path:
    """Ask Windows for the Downloads folder (works even if it was moved)."""
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

    # FOLDERID_Downloads = {374DE290-123F-4565-9164-39C4925E467B}
    folder_id = GUID(0x374DE290, 0x123F, 0x4565,
                     (ctypes.c_ubyte * 8)(0x91, 0x64, 0x39, 0xC4, 0x92, 0x5E, 0x46, 0x7B))
    shell32, ole32 = ctypes.windll.shell32, ctypes.windll.ole32
    shell32.SHGetKnownFolderPath.argtypes = [
        ctypes.POINTER(GUID), wintypes.DWORD, wintypes.HANDLE,
        ctypes.POINTER(ctypes.c_wchar_p)]
    shell32.SHGetKnownFolderPath.restype = ctypes.c_long
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    buffer = ctypes.c_wchar_p()
    result = shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(buffer))
    try:
        if result != 0 or not buffer.value:
            raise OSError(f"SHGetKnownFolderPath failed (HRESULT {result})")
        return Path(buffer.value)
    finally:
        ole32.CoTaskMemFree(ctypes.cast(buffer, ctypes.c_void_p))


def get_downloads_dir() -> Path:
    """The user's Downloads folder; falls back to ~/Downloads if it cannot be determined."""
    if sys.platform == "win32":
        try:
            return _known_folder_downloads()
        except Exception:  # noqa: BLE001 - any failure must fall back safely
            log.exception("Could not read the Downloads known folder; using fallback.")
    return Path.home() / "Downloads"


def default_startup_command() -> str:
    """Command registered in Windows Startup for Cinora."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    entry = Path(__file__).resolve().parents[3] / "main.py"
    return f'"{sys.executable}" "{entry}"'


def is_startup_enabled(app_name: str = APP_NAME) -> bool:
    """True if Cinora is registered in the current user's Windows Run key."""
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, app_name)
            return bool(value)
    except OSError:
        return False


def set_startup_enabled(
    enabled: bool,
    *,
    command: str | None = None,
    app_name: str = APP_NAME,
) -> None:
    """Enable or disable launching Cinora at Windows user sign-in."""
    if sys.platform != "win32":
        return
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY_PATH) as key:
        if enabled:
            winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, command or default_startup_command())
        else:
            try:
                winreg.DeleteValue(key, app_name)
            except FileNotFoundError:
                pass
