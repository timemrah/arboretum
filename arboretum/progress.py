"""Progress of long work, for whoever shows it (D47).

The core reports what it is doing through a plain callable, so it stays free
of GTK; the GUI turns the events into a status bar. Reporting never changes
what the work does, and a reporter that fails is ignored by the caller.
"""

from __future__ import annotations

import re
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
