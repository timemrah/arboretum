"""Sync levels and triggers, set per path, inherited downward (D24, D34).

Per machine (D26): stored in the machine's config, never in the tree file.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

from arboretum import paths


class Level(IntEnum):
    FREE = 0        # Serbest: Arboretum does nothing by itself
    SYNC = 2        # Senkron: clone if missing, pull, push, rebase when diverged
    AUTOCOMMIT = 3  # Senkron(commit): Senkron, committing uncommitted changes first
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


AUTO = "auto"
MANUAL = "manual"
TRIGGERS = (AUTO, MANUAL)

DEFAULT_LEVEL = Level.FREE
DEFAULT_TRIGGER = AUTO


@dataclass(frozen=True)
class Effective:
    level: Level
    trigger: str
    level_from: str | None     # path where the level was set; None = default
    trigger_from: str | None


def resolve(settings: dict[str, dict], path: str) -> Effective:
    """Effective level and trigger for *path*. Keys of *settings* are tree paths,
    "" is the root (the machine's global mode)."""
    level, level_from = DEFAULT_LEVEL, None
    trigger, trigger_from = DEFAULT_TRIGGER, None
    for p in ["", *paths.ancestors(path), path] if path else [""]:
        s = settings.get(p)
        if not s:
            continue
        if "level" in s:
            level, level_from = Level.parse(str(s["level"]), legacy=True), p
        if s.get("trigger") in TRIGGERS:
            trigger, trigger_from = s["trigger"], p
    return Effective(level, trigger, level_from, trigger_from)


def one_shot(level: Level) -> Level:
    """Level used by "Şimdi senkronla": pull and push once; auto-commit only
    where the level already allows it."""
    return max(level, Level.SYNC)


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
