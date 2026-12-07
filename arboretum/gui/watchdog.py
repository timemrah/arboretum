"""Write down where the app was when it stops answering (D55).

The UI thread re-arms faulthandler's timer every second; if the main loop is
stuck for STALL seconds, faulthandler's own C thread writes every thread's
stack to hang.log in the state dir, even when Python cannot run. The
maintainer once had to force-quit the app during a long download and nothing
told what it was doing; the next time the log does."""

from __future__ import annotations

import faulthandler
import time

from gi.repository import GLib

from arboretum import config

STALL = 6       # seconds; GNOME asks to force quit after about 5


def start() -> None:
    try:
        path = config.state_dir() / "hang.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        log = open(path, "a", buffering=1, encoding="utf-8")  # noqa: SIM115 - open for the app's life
    except OSError:
        return
    log.write(f"--- started {time.strftime('%Y-%m-%d %H:%M:%S')}; a stack below means a stall "
              f"of {STALL}s or more\n")

    def tick() -> bool:
        faulthandler.dump_traceback_later(STALL, repeat=False, file=log)
        return GLib.SOURCE_CONTINUE
    tick()
    GLib.timeout_add_seconds(1, tick)
