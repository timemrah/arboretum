"""Move files to the desktop trash (D22). Never a permanent delete: if the
trash is unavailable the error propagates and nothing is removed."""

from __future__ import annotations

from pathlib import Path


class TrashError(OSError):
    pass


def trash(path: Path) -> None:
    import gi

    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib

    try:
        Gio.File.new_for_path(str(path)).trash(None)
    except GLib.Error as exc:
        raise TrashError(f"could not move {path} to the trash: {exc.message}") from exc
