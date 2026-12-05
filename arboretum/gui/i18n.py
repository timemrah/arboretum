"""gettext for the GUI (D18): English source strings, Turkish shipped."""

from __future__ import annotations

import gettext
import os
from pathlib import Path

DOMAIN = "arboretum"


def _localedir() -> str | None:
    env = os.environ.get("ARBORETUM_LOCALEDIR")
    if env:
        return env
    source = Path(__file__).resolve().parents[2] / "build" / "locale"   # running from the repo
    return str(source) if source.is_dir() else None                     # None: /usr/share/locale


_t = gettext.translation(DOMAIN, localedir=_localedir(), fallback=True)
_ = _t.gettext
ngettext = _t.ngettext
