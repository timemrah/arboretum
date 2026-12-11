"""Read an existing folder tree into a Tree (D5, D29).

Rules while walking the root:
- a directory with .git is a repo: recorded, never descended into;
- a directory that directly holds files is a non-git project: reported only;
- a directory that holds only directories (or nothing) is a tree folder;
- hidden entries, symlinks and excluded paths are skipped.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from arboretum import gitops, paths, remotes
from arboretum.tree import Tree


@dataclass
class ScanResult:
    tree: Tree
    projects: list[str] = field(default_factory=list)     # non-git project folders
    no_remote: list[str] = field(default_factory=list)    # repos without origin
    unreadable: list[str] = field(default_factory=list)



def _plain_dir(d: os.DirEntry) -> bool:
    """A directory that is neither a symlink nor a Windows junction: the scan
    never follows a link out of the root."""
    return d.is_dir(follow_symlinks=False) and not d.is_junction()

def scan(root: Path, exclude: list[str] = (), skip: list[str] = ()) -> ScanResult:
    """*exclude*: never read (off-limits). *skip*: known paths to leave out
    (orphans), read but not reported."""
    res = ScanResult(Tree())
    stack = [""]
    while stack:
        rel = stack.pop()
        here = root / rel if rel else root
        try:
            with os.scandir(here) as it:
                items = [d for d in it if not d.name.startswith(".") or d.name == ".git"]
        except OSError:
            res.unreadable.append(rel or ".")
            continue
        if rel and any(d.name == ".git" for d in items):
            origin = gitops.origin_url(here)
            if origin:
                res.tree.entries[rel] = _entry(rel, origin)
            else:
                res.no_remote.append(rel)
            continue
        visible = [d for d in items if d.name != ".git"]
        if rel and any(not _plain_dir(d) for d in visible):
            res.projects.append(rel)
            continue
        if rel:
            res.tree.folders.add(rel)
        for d in visible:
            if not _plain_dir(d):
                continue
            child = paths.join(rel, d.name)
            if any(paths.is_within(child, x) for x in exclude):
                continue
            if any(paths.is_within(child, s) for s in skip):
                continue
            stack.append(child)
    res.projects.sort()
    res.no_remote.sort()
    return res


def _entry(rel: str, origin: str):
    from arboretum.tree import Entry
    return Entry(rel, remotes.redact(origin))


@dataclass
class Adoption:
    added: list[str] = field(default_factory=list)
    folders_added: list[str] = field(default_factory=list)
    duplicates: list[tuple[str, str]] = field(default_factory=list)  # (disk path, tree path)
    conflicts: list[str] = field(default_factory=list)


def adopt(tree: Tree, scanned: Tree) -> Adoption:
    """Add what the disk has and the tree lacks. Never removes anything.

    A disk repo whose remote the tree already places elsewhere is not added
    (D31: the user either moves it into place or leaves it unmanaged).
    """
    out = Adoption()
    folders = tree.all_folders()
    for p, e in sorted(scanned.entries.items()):
        if p in tree.entries:
            if not remotes.same(tree.entries[p].remote, e.remote):
                out.conflicts.append(p)
            continue
        elsewhere = [x.path for x in tree.find_remote(e.remote)]
        if elsewhere:
            out.duplicates.append((p, elsewhere[0]))
            continue
        if p in folders and not any(paths.is_within(x, p) for x in tree.entries):
            # A tree folder that the user turned into a clone on disk (cloned
            # or git-inited it in place): from now on it is that repo. Tree
            # folders below it are now the repo's own folders, so they leave
            # the tree. One that holds a repo stays a folder: a repo cannot
            # contain entries.
            tree.folders.difference_update({f for f in tree.folders if paths.is_within(f, p)})
            tree.entries[p] = e
            out.added.append(p)
            continue
        if p in folders or tree.entry_containing(p):
            out.conflicts.append(p)
            continue
        tree.entries[p] = e
        out.added.append(p)
    folders = tree.all_folders()
    for f in sorted(scanned.minimal_folders()):
        if f in folders or f in tree.entries or tree.entry_containing(f):
            continue
        tree.folders.add(f)
        out.folders_added.append(f)
    return out
