"""Entry point of the frozen Windows app (D89).

The build has no console: stdout and stderr are None there, so whatever the
app, GTK or a traceback prints goes to arboretum.log next to the app's state
(%LOCALAPPDATA%\\Arboretum), rewritten at each start. A friend reporting a
problem can send that file.
"""

import os
import sys


def _log_output() -> None:
    if sys.stdout is not None and sys.stderr is not None:
        return
    from arboretum import system
    try:
        d = system.state_dir()
        d.mkdir(parents=True, exist_ok=True)
        log = open(d / "arboretum.log", "w", buffering=1, encoding="utf-8", errors="replace")  # noqa: SIM115
    except OSError:
        log = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log


_log_output()

from arboretum.cli import main  # noqa: E402

sys.exit(main())
