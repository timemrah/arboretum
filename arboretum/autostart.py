"""Start at login (D51): an XDG autostart entry that opens the app in the
background (no window, only the tray icon). Off until the user turns it on.

Only the file this module writes is ever removed: a hand-made entry with the
same name, without our marker, is left alone."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

APP_ID = "io.github.timemrah.Arboretum"
BACKGROUND = "--background"
MARKER = "X-Arboretum-Autostart=true"


def path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(base) / "autostart" / f"{APP_ID}.desktop"


def command() -> str:
    """The installed `arboretum` (the .deb's or the local launcher's); a bare
    name if neither is on PATH, so the session looks it up at login."""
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
    try:
        return MARKER in path().read_text(encoding="utf-8")
    except OSError:
        return False


def set_enabled(on: bool, cmd: str | None = None) -> None:
    p = path()
    if on:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(entry(cmd or command()), encoding="utf-8")
        os.replace(tmp, p)
    elif enabled():
        p.unlink()
