"""Tree paths: POSIX, relative to the root, validated before they touch disk.

A tree file comes from another machine, possibly edited by hand or by a
buggy version; a path like "../x" or "/etc" in it must never reach the
filesystem.
"""

from __future__ import annotations


class PathError(ValueError):
    pass


def check(path: str) -> str:
    """Return *path* if it is a valid tree path, else raise PathError."""
    if not isinstance(path, str) or not path:
        raise PathError("empty path")
    if "\\" in path or "\0" in path:
        raise PathError(f"invalid character in path: {path!r}")
    if path.startswith("/"):
        raise PathError(f"absolute path: {path!r}")
    parts = path.split("/")
    for part in parts:
        if part in ("", ".", ".."):
            raise PathError(f"invalid path component in {path!r}")
        if part.startswith("."):
            # Hidden names never come from a scan; in a tree file they can only
            # aim at .git or dotfiles.
            raise PathError(f"hidden path component in {path!r}")
    return path


def parent(path: str) -> str:
    """Parent tree path; "" for a top-level path."""
    return path.rpartition("/")[0]


def name(path: str) -> str:
    return path.rpartition("/")[2]


def join(base: str, child: str) -> str:
    return f"{base}/{child}" if base else child


def ancestors(path: str) -> list[str]:
    """Proper ancestors, outermost first: "a/b/c" -> ["a", "a/b"]."""
    parts = path.split("/")
    return ["/".join(parts[:i]) for i in range(1, len(parts))]


def is_within(path: str, base: str) -> bool:
    """True if *path* equals *base* or lies below it. "" is the root."""
    if base == "":
        return True
    return path == base or path.startswith(base + "/")


def rebase(path: str, old: str, new: str) -> str:
    """Move *path* from under *old* to under *new*. *path* must be within *old*."""
    if path == old:
        return new
    return join(new, path[len(old) + 1:])
