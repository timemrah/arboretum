"""Progress of long work, for whoever shows it (D47).

The core reports what it is doing through a plain callable, so it stays free
of GTK; the GUI turns the events into a status bar. Reporting never changes
what the work does, and a reporter that fails is ignored by the caller.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable
from dataclasses import dataclass

# Steps of one repo or one folder.
START = "start"         # a repo of a multi-repo run begins
FINISHED = "finished"   # a repo of a multi-repo run is done
CLONE = "clone"
FETCH = "fetch"
PUSH = "push"
COUNT = "count"         # walking a folder's files
COMMIT = "commit"       # git init / add / commit
CREATE = "create"       # creating the repo on GitHub


@dataclass(frozen=True)
class Progress:
    step: str = ""
    path: str = ""                  # repo or folder the step is about
    done: int = 0                   # repos finished in this run
    total: int = 0                  # repos in this run; 0 or 1: a single item
    phase: str = ""                 # git's transfer phase, e.g. "Receiving objects"
    percent: int | None = None      # of that phase
    detail: str = ""                # git's size and speed, or a file count


Reporter = Callable[[Progress], None]


class Cancel:
    """Stop asked by the user (D56), honoured by the worker threads: a repo
    not yet started is skipped, a running network git process (clone, fetch,
    push) is ended through the hooks gitops adds. Local steps (status,
    fast-forward, rebase, commit) are left to finish, so a repo is never
    left half-rebased. Plain threading, no GTK: the CLI may use it too."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._hooks: dict[int, Callable[[], None]] = {}
        self._next = 0

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        self._event.set()
        with self._lock:
            hooks = list(self._hooks.values())
        for hook in hooks:
            try:
                hook()
            except Exception:       # a process that just ended is fine
                pass

    def add(self, hook: Callable[[], None]) -> int:
        """Run *hook* on cancel; at once if already cancelled."""
        with self._lock:
            self._next += 1
            key = self._next
            self._hooks[key] = hook
        if self.cancelled:
            hook()
        return key

    def remove(self, key: int) -> None:
        with self._lock:
            self._hooks.pop(key, None)

# "Receiving objects:  45% (450/1000), 12.34 MiB | 5.00 MiB/s"
# "Resolving deltas: 100% (5/5), done."   "remote: Counting objects:  50% (1/2)"
_GIT = re.compile(r"^(remote: )?([A-Za-z][A-Za-z ]*?):\s+(\d{1,3})% \(\d+/\d+\)(.*)$")


def parse_git(line: str) -> tuple[str, int, str] | None:
    """(phase, percent, detail) of a git progress line; None for other lines.
    Phases the server reports are folded into "remote"."""
    m = _GIT.match(line.strip())
    if not m:
        return None
    detail = m.group(4).strip().removeprefix(",").strip()
    detail = re.sub(r",?\s*done\.?$", "", detail).strip()
    phase = "remote" if m.group(1) else m.group(2)
    return phase, min(int(m.group(3)), 100), detail
