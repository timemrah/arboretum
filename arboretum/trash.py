"""Move files to the desktop trash (D22). Never a permanent delete: if the
trash is unavailable the error propagates and nothing is removed."""

from __future__ import annotations

import os
from pathlib import Path

from arboretum import system


class TrashError(OSError):
    pass


def trash(path: Path) -> None:
    if system.IS_WINDOWS:
        _trash_windows(path)
        return
    import gi

    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib

    try:
        Gio.File.new_for_path(str(path)).trash(None)
    except GLib.Error as exc:
        raise TrashError(f"could not move {path} to the trash: {exc.message}") from exc


_DRIVE_FIXED = 3
_FO_DELETE = 3
_FOF_SILENT = 0x0004
_FOF_NOCONFIRMATION = 0x0010
_FOF_ALLOWUNDO = 0x0040
_FOF_NOERRORUI = 0x0400
_FOF_WANTNUKEWARNING = 0x4000


def _trash_windows(path: Path) -> None:
    """The Recycle Bin through SHFileOperationW. Removable and network drives
    have no Recycle Bin, and there Windows would delete for good: refused
    before asking. FOF_WANTNUKEWARNING is the backstop: should Windows still
    decide to destroy the files, it asks the user first instead of doing it."""
    import ctypes
    from ctypes import wintypes

    full = os.path.abspath(path)
    drive = os.path.splitdrive(full)[0]
    if not drive:
        raise TrashError(f"could not move {path} to the trash: no drive")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
    kernel.GetDriveTypeW.restype = wintypes.UINT
    if kernel.GetDriveTypeW(drive + "\\") != _DRIVE_FIXED:
        raise TrashError(f"could not move {path} to the trash: {drive} has no Recycle Bin "
                         "(removable or network drive)")

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort),
                    ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                    ("lpszProgressTitle", wintypes.LPCWSTR)]

    shell = ctypes.WinDLL("shell32")
    shell.SHFileOperationW.argtypes = [ctypes.POINTER(SHFILEOPSTRUCTW)]
    shell.SHFileOperationW.restype = ctypes.c_int
    op = SHFILEOPSTRUCTW(wFunc=_FO_DELETE, pFrom=full + "\0",   # the API wants a double NUL
                         fFlags=_FOF_ALLOWUNDO | _FOF_NOCONFIRMATION | _FOF_SILENT | _FOF_NOERRORUI
                         | _FOF_WANTNUKEWARNING)
    err = shell.SHFileOperationW(ctypes.byref(op))
    if err or op.fAnyOperationsAborted:
        raise TrashError(f"could not move {path} to the trash (error {err:#x})")
