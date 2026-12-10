"""gettext for the GUI (D18): English source strings, Turkish shipped."""

from __future__ import annotations

import gettext
import os
import sys
from pathlib import Path

DOMAIN = "arboretum"


def _localedir() -> str | None:
    env = os.environ.get("ARBORETUM_LOCALEDIR")
    if env:
        return env
    if getattr(sys, "frozen", False):                                   # Windows build (D89)
        return str(Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "share" / "locale")
    source = Path(__file__).resolve().parents[2] / "build" / "locale"   # running from the repo
    return str(source) if source.is_dir() else None                     # None: /usr/share/locale


def windows_languages(lcid: int) -> list[str] | None:
    """gettext languages for a Windows UI language id (0x041f -> tr_TR, tr)."""
    import locale
    name = locale.windows_locale.get(lcid)
    if not name:
        return None
    return [name, name.partition("_")[0]]


def _languages() -> list[str] | None:
    """None lets gettext read LANGUAGE / LC_ALL / LANG as usual. Windows sets
    none of them: there the user's display language decides."""
    if os.name != "nt" or any(os.environ.get(v) for v in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG")):
        return None
    try:
        import ctypes
        return windows_languages(ctypes.windll.kernel32.GetUserDefaultUILanguage())
    except (OSError, AttributeError):
        return None


_t = gettext.translation(DOMAIN, localedir=_localedir(), languages=_languages(), fallback=True)
_ = _t.gettext
ngettext = _t.ngettext
