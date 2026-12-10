"""Bring the disk in line with the tree, without ever deleting user data.

Only empty directories are removed, with os.rmdir, which refuses anything
non-empty. Everything else that does not fit is reported.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from arboretum import gitops, paths, remotes, system
from arboretum.tree import Changes, Entry, Tree


class UnsafePath(ValueError):
    """A tree path that would leave the root on this disk."""


def safe_path(root: Path, rel: str, allow_final_symlink: bool = False) -> Path:
    """root/rel, refusing any symlink on the way and anything that resolves
    outside the root. A tree file or a fetched repo's contents must never make
    the app write, move or trash outside the root."""
    if not rel:
        return root
    cur = root
    parts = rel.split("/")
    for i, part in enumerate(parts):
        # On Windows "a:b" names an alternate data stream and "CON" a device:
        # a tree file from Linux must not reach either.
        if system.IS_WINDOWS and (problem := system.windows_name_problem(part)):
            raise UnsafePath(f"{rel}: {part!r} {problem} and cannot exist on Windows")
        cur = cur / part
        if system.is_link(cur) and not (allow_final_symlink and i == len(parts) - 1):
            raise UnsafePath(f"{rel}: {'/'.join(parts[:i + 1])} is a symbolic link")
    real_root = os.path.realpath(root)
    check = cur.parent if allow_final_symlink else cur
    real = os.path.realpath(check)
    if not system.same_or_inside(real, real_root):
        raise UnsafePath(f"{rel}: resolves outside the root")
    return cur


class DiskState(Enum):
    UNSAFE = "unsafe"
    MISSING = "missing"
    PLACEHOLDER = "placeholder"
    FETCHED = "fetched"
    WRONG_ORIGIN = "wrong-origin"
    NOT_EMPTY = "not-empty"
    NOT_A_DIR = "not-a-dir"


def probe(root: Path, entry: Entry) -> DiskState:
    try:
        p = safe_path(root, entry.path)
    except UnsafePath:
        return DiskState.UNSAFE
    if not p.exists() and not system.is_link(p):
        return DiskState.MISSING
    if system.is_link(p) or not p.is_dir():
        return DiskState.NOT_A_DIR
    if gitops.is_repo(p):
        origin = gitops.origin_url(p)
        if origin and remotes.same(origin, entry.remote):
            return DiskState.FETCHED
        return DiskState.WRONG_ORIGIN
    if any(p.iterdir()):
        return DiskState.NOT_EMPTY
    return DiskState.PLACEHOLDER


@dataclass
class DiskReport:
    created: list[str] = field(default_factory=list)
    moved: list[tuple[str, str]] = field(default_factory=list)
    removed_empty: list[str] = field(default_factory=list)
    orphaned: list[str] = field(default_factory=list)
    needs_confirmation: list[tuple[str, str]] = field(default_factory=list)  # (old, new)
    problems: list[str] = field(default_factory=list)

    def extend(self, other: DiskReport) -> None:
        for name in self.__dataclass_fields__:
            getattr(self, name).extend(getattr(other, name))


def _excluded(path: str, exclude: list[str]) -> bool:
    return any(paths.is_within(path, x) for x in exclude)


def ensure_tree(root: Path, tree: Tree, exclude: list[str] = ()) -> DiskReport:
    """Create every tree folder and every placeholder that is missing."""
    rep = DiskReport()
    root.mkdir(parents=True, exist_ok=True)
    for f in sorted(tree.all_folders()):
        if _excluded(f, exclude):
            continue
        try:
            p = safe_path(root, f)
        except UnsafePath as exc:
            rep.problems.append(str(exc))
            continue
        if p.is_dir() and not system.is_link(p):
            continue
        if p.exists() or system.is_link(p):
            rep.problems.append(f"{f}: expected a folder, found a file")
            continue
        p.mkdir(parents=True)
        rep.created.append(f)
    for e in tree.entries_within(""):
        if _excluded(e.path, exclude):
            continue
        state = probe(root, e)
        if state == DiskState.MISSING:
            (root / e.path).mkdir(parents=True)
            rep.created.append(e.path)
        elif state == DiskState.WRONG_ORIGIN:
            rep.problems.append(f"{e.path}: a different repository is there")
        elif state == DiskState.NOT_EMPTY:
            rep.problems.append(f"{e.path}: folder is not empty and not a repository")
        elif state == DiskState.NOT_A_DIR:
            rep.problems.append(f"{e.path}: expected a folder, found a file")
        elif state == DiskState.UNSAFE:
            rep.problems.append(f"{e.path}: path goes through a symbolic link, left alone")
    return rep


def is_clean(path: Path) -> bool:
    st = gitops.status(path)
    return not st.has_local_edits and not st.in_progress


def _rename(src: Path, dst: Path) -> None:
    """Rename *src* to *dst*; *dst* may exist only as an empty directory."""
    if dst.exists():
        dst.rmdir()                      # raises if not empty: nothing is lost
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.rename(src, dst)


def remove_empty_dirs(root: Path, candidates: list[str], keep: set[str]) -> list[str]:
    """rmdir each candidate (deepest first) that is empty and not in *keep*."""
    removed = []
    for rel in sorted(set(candidates), key=lambda p: p.count("/"), reverse=True):
        if rel in keep:
            continue
        try:
            safe_path(root, rel).rmdir()
        except (UnsafePath, OSError):
            continue
        removed.append(rel)
    return removed


def apply_changes(root: Path, changes: Changes, new: Tree, exclude: list[str] = (),
                  confirmed_moves: set[str] = frozenset()) -> DiskReport:
    """Carry tree changes that came from elsewhere onto this disk (D35).

    *confirmed_moves*: old paths of fetched repos with local edits that the
    user agreed to move anyway.
    """
    rep = DiskReport()
    vacated: list[str] = []
    for old, new_e in changes.moved:
        if _excluded(old.path, exclude) or _excluded(new_e.path, exclude):
            continue
        state = probe(root, old)
        try:
            src, dst = safe_path(root, old.path), safe_path(root, new_e.path)
        except UnsafePath as exc:
            rep.problems.append(str(exc))
            continue
        if state == DiskState.MISSING:
            continue
        if state == DiskState.PLACEHOLDER:
            src.rmdir()
            vacated.append(old.path)
            continue
        if state != DiskState.FETCHED:
            rep.problems.append(f"{old.path}: cannot move, unexpected content")
            continue
        if dst.exists() and (not dst.is_dir() or any(dst.iterdir())):
            rep.problems.append(f"{new_e.path}: target is not empty, {old.path} not moved")
            continue
        if not is_clean(src) and old.path not in confirmed_moves:
            rep.needs_confirmation.append((old.path, new_e.path))
            continue
        _rename(src, dst)
        rep.moved.append((old.path, new_e.path))
        vacated.append(old.path)
    for e in changes.removed:
        if _excluded(e.path, exclude):
            continue
        state = probe(root, e)
        if state == DiskState.PLACEHOLDER:
            (root / e.path).rmdir()
            rep.removed_empty.append(e.path)
            vacated.append(e.path)
        elif state in (DiskState.FETCHED, DiskState.WRONG_ORIGIN, DiskState.NOT_EMPTY):
            rep.orphaned.append(e.path)
    for _old, new_e in changes.remote_changed:
        if probe(root, new_e) == DiskState.WRONG_ORIGIN:
            rep.problems.append(f"{new_e.path}: tree now points to {remotes.redact(new_e.remote)}")
    # Folders left empty by moves and removals go, unless the tree still has them.
    candidates = list(changes.folders_removed)
    for v in vacated:
        candidates.extend(paths.ancestors(v))
    keep = new.all_folders() | set(new.entries)
    rep.removed_empty.extend(remove_empty_dirs(root, candidates, keep))
    rep.extend(ensure_tree(root, new, exclude))
    return rep
