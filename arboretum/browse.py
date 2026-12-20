"""What the file manager shows in one folder (D22): the disk merged with the
tree. Free of GTK so it can be tested."""

from __future__ import annotations

import os
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING

from arboretum import disk, paths
from arboretum.disk import DiskState
from arboretum.levels import Effective

if TYPE_CHECKING:
    from arboretum.workspace import Workspace


class Kind(StrEnum):
    FOLDER = "folder"        # tree folder (category)
    REPO = "repo"            # tree entry
    LOOSE_REPO = "loose"     # git repo on disk the tree does not hold (orphan, no remote)
    PROJECT = "project"      # non-git folder that holds files, stays on this machine (D29)
    DIR = "dir"              # folder inside a repo, or one the tree does not know
    FILE = "file"
    LINK = "link"


_UNUSABLE = (DiskState.MISSING, DiskState.NOT_A_DIR, DiskState.UNSAFE)


@dataclass
class Item:
    name: str
    path: str
    kind: Kind
    state: DiskState | None = None        # repos only
    level: Effective | None = None        # tree items only
    explicit: bool = False                # automatic sync set on this item itself
    repos: int = 0                        # entries below a folder
    last: dict | None = None              # last get/sync outcome
    orphan: bool = False

    @property
    def enterable(self) -> bool:
        if self.kind in (Kind.FILE, Kind.LINK):
            return False
        return self.state not in _UNUSABLE

    @property
    def in_tree(self) -> bool:
        return self.kind in (Kind.FOLDER, Kind.REPO)


# Kinds the repos panel may place repos into when selected.
_HOLDS_REPOS = (Kind.FOLDER, Kind.PROJECT, Kind.DIR)


def downloaded(item: Item) -> bool:
    """A repo on this computer: listed first, in a group of its own
    (maintainer, 2026-12-08, D52)."""
    return (item.kind == Kind.REPO and item.state == DiskState.FETCHED) or item.kind == Kind.LOOSE_REPO


def place_target(cwd: str, selected: Item | None) -> str:
    """Where the repos panel places repos: a folder selected in the list,
    otherwise the folder on screen. Lets the user place without entering the
    folder first (maintainer, 2026-12-06)."""
    if selected is not None and selected.kind in _HOLDS_REPOS and selected.enterable:
        return selected.path
    return cwd


def terminal_target(cwd: str, selected: Item | None, entry_containing) -> str | None:
    """The folder whose terminal the side panel shows (D49, D53): any folder
    selected in the list (a repo, downloaded or not, or a plain folder);
    with nothing selected, the repo the folder on screen belongs to, else
    that folder itself (the root is ""). A file, or a folder that is not on
    disk, gives None: the panel stays as it is. *entry_containing* is
    Tree.entry_containing, passed in to keep this free of I/O."""
    if selected is not None:
        return selected.path if selected.enterable else None
    entry = entry_containing(cwd) if cwd else None
    return entry.path if entry is not None else cwd


def reveal_target(path: str) -> tuple[str, str | None]:
    """Where the left side goes to point at a terminal's folder (maintainer,
    D86): its parent folder with *path* selected, the inverse of
    terminal_target. The root has no row of its own, so it is shown with
    nothing selected."""
    return (paths.parent(path), path) if path else ("", None)


def git_folder(root: Path, rel: str) -> bool:
    """*rel* is a git work tree or lies inside one, below *root*. Shown on
    the terminal panel: green repo or red plain folder (D53)."""
    return git_top(root, rel) is not None


def git_top(root: Path, rel: str) -> str | None:
    """The work tree *rel* lies in, relative to *root*, or None: groups the
    panel's tabs of a git repo outside the tree (D109)."""
    try:
        p = disk.safe_path(root, rel)
    except disk.UnsafePath:
        return None
    for d in (p, *p.parents):
        if (d / ".git").exists():
            return d.relative_to(root).as_posix() if d != root else ""
        if d == root:
            return None
    return None


def _has_files(path: str) -> bool:
    try:
        with os.scandir(path) as it:
            return any(not e.name.startswith(".") and e.is_file(follow_symlinks=False) for e in it)
    except OSError:
        return False


def inside_repo(ws: Workspace, rel: str) -> bool:
    """True when *rel* is a repo of the tree or lies inside one."""
    return bool(rel) and ws.tree.entry_containing(rel) is not None


def list_folder(ws: Workspace, rel: str) -> list[Item]:
    """Items directly inside *rel*: what is on disk plus tree items that
    should be there but are missing. Hidden names and off-limits folders are
    never listed."""
    root = ws.root
    base = disk.safe_path(root, rel) if rel else root
    entries = ws.tree.entries
    folders = ws.tree.all_folders()
    in_repo = inside_repo(ws, rel)
    out: dict[str, Item] = {}

    def excluded(p: str) -> bool:
        return any(paths.is_within(p, x) for x in ws.cfg.exclude)

    with os.scandir(base) as it:
        listing = sorted(it, key=lambda d: d.name)
    for d in listing:
        if d.name.startswith("."):
            continue
        p = paths.join(rel, d.name)
        if excluded(p):
            continue
        if d.is_symlink() or d.is_junction():
            kind = Kind.LINK
        elif in_repo:
            kind = Kind.DIR if d.is_dir() else Kind.FILE
        elif p in entries:
            kind = Kind.REPO
        elif d.is_dir():
            if p in folders:
                kind = Kind.FOLDER
            elif (Path(d.path) / ".git").exists():
                kind = Kind.LOOSE_REPO
            elif _has_files(d.path):
                kind = Kind.PROJECT
            else:
                kind = Kind.DIR
        else:
            kind = Kind.FILE
        out[p] = Item(d.name, p, kind)
    if not in_repo:
        for p in list(entries) + sorted(folders):
            if paths.parent(p) == rel and p not in out and not excluded(p):
                out[p] = Item(paths.name(p), p, Kind.REPO if p in entries else Kind.FOLDER)
    for item in out.values():
        _fill(ws, item, folders)
    return sorted(out.values(), key=lambda i: (not downloaded(i), not i.enterable, i.name.casefold()))


def _fill(ws: Workspace, item: Item, folders: set[str]) -> None:
    if item.kind == Kind.REPO:
        item.state = disk.probe(ws.root, ws.tree.entries[item.path])
        item.last = ws.state.last_sync.get(item.path)
    elif item.kind == Kind.FOLDER:
        item.repos = len(ws.entries(item.path))
        if not (ws.root / item.path).is_dir():
            item.state = DiskState.MISSING
    elif item.kind == Kind.LOOSE_REPO:
        item.orphan = item.path in ws.state.orphans
    if item.in_tree:
        item.level = ws.effective(item.path)
        item.explicit = item.path in ws.cfg.levels
