"""The automatic sync setting, set per path, inherited downward (D24, D54).
A level says only what the timer does; Sync Now ignores it (D54).

Per machine (D26): stored in the machine's config, never in the tree file.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

from arboretum import paths


class Level(IntEnum):
    FREE = 0        # Kapalı: nothing runs by itself
    SYNC = 2        # Otomatik eşitleme: pull, push, rebase when diverged
    AUTOCOMMIT = 3  # Otomatik commit ve eşitleme: commit changes first
    # 1 was "İndir ve güncel tut" (pull, never push); retired by the maintainer
    # (D44). The numbers stay so L2/L3 in existing configs keep their meaning.

    @classmethod
    def parse(cls, text: str, legacy: bool = False) -> Level:
        """*legacy*: reading a stored config, which may predate D44."""
        t = text.strip().upper()
        if legacy and t in ("L1", "FETCH"):
            # Stopping automatic work is safe; starting to push would not be.
            return cls.FREE
        aliases = {"L0": 0, "FREE": 0, "PLACE": 0, "L2": 2, "SYNC": 2,
                   "L3": 3, "AUTOCOMMIT": 3, "COMMIT": 3}
        if t not in aliases:
            raise ValueError(f"unknown level {text!r} (use L0, L2 or L3)")
        return cls(aliases[t])

    @property
    def label(self) -> str:
        return f"L{int(self)}"


DEFAULT_LEVEL = Level.FREE

# Before D54 a path could also carry a trigger, "auto" or "manual"; only
# migrate() still reads it.
_AUTO, _MANUAL = "auto", "manual"


@dataclass(frozen=True)
class Effective:
    level: Level
    level_from: str | None     # path where the level was set; None = default


def resolve(settings: dict[str, dict], path: str) -> Effective:
    """Effective level for *path*. Keys of *settings* are tree paths, "" is
    the root (the machine's global mode)."""
    level, level_from = DEFAULT_LEVEL, None
    for p in ["", *paths.ancestors(path), path] if path else [""]:
        s = settings.get(p)
        if s and "level" in s:
            level, level_from = Level.parse(str(s["level"]), legacy=True), p
    return Effective(level, level_from)


def migrate(settings: dict[str, dict]) -> dict[str, dict]:
    """Settings without triggers (D54), the timer doing exactly what it did:
    a level ran by itself only where the inherited trigger was automatic, so
    each key gets the level that ran there, Free under "manual"."""
    if not any("trigger" in s for s in settings.values()):
        return settings
    out = {}
    for p in settings:
        level, trigger = DEFAULT_LEVEL, _AUTO
        for q in ["", *paths.ancestors(p), p] if p else [""]:
            s = settings.get(q) or {}
            if "level" in s:
                level = Level.parse(str(s["level"]), legacy=True)
            if s.get("trigger") in (_AUTO, _MANUAL):
                trigger = s["trigger"]
        out[p] = {"level": (level if trigger == _AUTO else Level.FREE).label}
    return out


def rebase_keys(settings: dict[str, dict], old: str, new: str) -> dict[str, dict]:
    """Settings after the tree path *old* moved to *new*."""
    out = {}
    for p, s in settings.items():
        if p and paths.is_within(p, old):
            out[paths.rebase(p, old, new)] = s
        else:
            out[p] = s
    return out


def drop_keys(settings: dict[str, dict], base: str) -> dict[str, dict]:
    return {p: s for p, s in settings.items() if not (p and paths.is_within(p, base))}
