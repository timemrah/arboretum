"""Tells the terminal panel when an agent opens another one (D119).

Event driven (D112: nothing polls while nothing happens): the agents' own
folders are watched, and a change there leads to a few looks at the running
processes. The end of a session comes from the kernel through a pidfd.
"""

from __future__ import annotations

import os
import threading

from gi.repository import Gio, GLib

from arboretum import agents

# A record appears moments after the first sign of its session.
LOOKS = (300, 2000, 6000)


class AgentWatch:
    def __init__(self, scan, found):
        """*scan* runs in a thread, its answer goes to *found* in the main loop."""
        self._scan, self._found = scan, found
        self._monitors: list[Gio.FileMonitor] = []
        self._left: list[int] = []
        self._again = False
        self._timer = 0

    def set_on(self, on: bool) -> None:
        """Watch only while a terminal is open."""
        if on == bool(self._monitors):
            return
        for m in self._monitors:
            m.cancel()
        self._monitors = []
        if not on:
            if self._timer:
                GLib.source_remove(self._timer)
            self._timer, self._left, self._again = 0, [], False
            return
        for folder in agents.watch_dirs():
            try:
                m = Gio.File.new_for_path(str(folder)).monitor_directory(Gio.FileMonitorFlags.NONE, None)
            except GLib.Error:
                continue
            m.connect("changed", self._changed)
            self._monitors.append(m)

    def _changed(self, *_a) -> None:
        if self._timer:
            self._again = True
            return
        self._left = list(LOOKS)
        self._next()

    def _next(self) -> None:
        if not self._left and self._again:
            self._again, self._left = False, list(LOOKS)
        self._timer = GLib.timeout_add(self._left.pop(0), self._look) if self._left else 0

    def _look(self) -> bool:
        def work():
            found = self._scan()
            GLib.idle_add(lambda: self._found(found) and False)
        threading.Thread(target=work, daemon=True).start()
        self._next()
        return GLib.SOURCE_REMOVE


def when_gone(pid: int, fn) -> None:
    """Call *fn* once process *pid* has ended."""
    try:
        fd = os.pidfd_open(pid)
    except OSError:
        GLib.idle_add(lambda: fn() and False)
        return

    def gone(*_a) -> bool:
        os.close(fd)
        fn()
        return GLib.SOURCE_REMOVE
    GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, fd, GLib.IOCondition.IN, gone)
