"""Start at login (D51): an XDG autostart entry that opens the app in the
background (no window, only the tray icon). Off until the user turns it on.

Only the file this module writes is ever removed: a hand-made entry with the
same name, without our marker, is left alone."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from arboretum import system

APP_ID = "io.github.timemrah.Arboretum"
BACKGROUND = "--background"
MARKER = "X-Arboretum-Autostart=true"


def path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(base) / "autostart" / f"{APP_ID}.desktop"


def command() -> str:
    """The installed `arboretum` (the .deb's or the local launcher's); a bare
    name if neither is on PATH, so the session looks it up at login. The
    Windows build is a frozen executable: that executable itself."""
    if getattr(sys, "frozen", False):
        return sys.executable
    return shutil.which("arboretum") or "arboretum"


def entry(cmd: str) -> str:
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Arboretum\n"
        f"Exec={_quote(cmd)} {BACKGROUND}\n"
        f"Icon={APP_ID}\n"
        "Terminal=false\n"
        "NoDisplay=true\n"
        "X-GNOME-Autostart-enabled=true\n"
        f"{MARKER}\n"
    )


def _quote(cmd: str) -> str:
    # Desktop Entry spec: a path with spaces or quotes goes in double quotes.
    if any(c in cmd for c in ' \t"\'\\$`'):
        return '"' + "".join("\\" + c if c in '"`$\\' else c for c in cmd) + '"'
    return cmd


def enabled() -> bool:
    if system.IS_WINDOWS:
        return _win_get() is not None
    try:
        return MARKER in path().read_text(encoding="utf-8")
    except OSError:
        return False


def set_enabled(on: bool, cmd: str | None = None) -> None:
    if system.IS_WINDOWS:
        _win_set(on, cmd or command())
        return
    p = path()
    if on:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(entry(cmd or command()), encoding="utf-8")
        os.replace(tmp, p)
    elif enabled():
        p.unlink()


# Windows (D87): a value under the user's Run key; no admin rights needed and
# no shortcut file (making a .lnk needs COM). Ours is the value of our name
# whose command ends in --background; anything else is left alone.
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def win_value(cmd: str) -> str:
    return f'"{cmd}" {BACKGROUND}'


def _win_get() -> str | None:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            value, _kind = winreg.QueryValueEx(key, APP_ID)
    except OSError:
        return None
    return value if isinstance(value, str) and value.rstrip().endswith(BACKGROUND) else None


def _win_set(on: bool, cmd: str) -> None:
    import winreg
    if on:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            winreg.SetValueEx(key, APP_ID, 0, winreg.REG_SZ, win_value(cmd))
    elif _win_get() is not None:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, APP_ID)
