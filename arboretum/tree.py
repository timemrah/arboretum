"""The tree: which repo lives at which path, plus folders that hold no repo.

Pure data and pure operations. Disk, git and storage live elsewhere.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

from arboretum import paths, remotes

FORMAT = "arboretum-tree"
VERSION = 1


class TreeError(ValueError):
    pass


@dataclass(frozen=True)
class Entry:
    path: str
    remote: str
    branch: str | None = None

    def to_json(self) -> dict:
        d = {"path": self.path, "remote": self.remote}
        if self.branch:
            d["branch"] = self.branch
        return d


@dataclass(frozen=True)
class Revision:
    id: str
    parent: str | None
    at: str
    by: str

    def to_json(self) -> dict:
        return {"id": self.id, "parent": self.parent, "at": self.at, "by": self.by}


@dataclass
class Tree:
    entries: dict[str, Entry] = field(default_factory=dict)
    folders: set[str] = field(default_factory=set)
    root_hint: str | None = None
    revision: Revision | None = None
    # Folders the user starred for quick access, in their order (D77). Any
    # path under the root, in the tree or not; part of the tree so they
    # travel to the other machines with it.
    favorites: list[str] = field(default_factory=list)

    # ---- queries -------------------------------------------------------

    def all_folders(self) -> set[str]:
        """Every tree folder: listed ones plus ancestors of entries and folders."""
        out = set(self.folders)
        for p in list(self.entries) + list(self.folders):
            out.update(paths.ancestors(p))
        return out

    def entries_within(self, base: str) -> list[Entry]:
        return [e for p, e in sorted(self.entries.items()) if paths.is_within(p, base)]

    def entry_containing(self, path: str) -> Entry | None:
        """The entry whose working tree contains *path* (or is *path*)."""
        for p in [path, *reversed(paths.ancestors(path))]:
            if p in self.entries:
                return self.entries[p]
        return None

    def find_remote(self, url: str) -> list[Entry]:
        k = remotes.key(url)
        return [e for _, e in sorted(self.entries.items()) if remotes.key(e.remote) == k]

    def nested_entries(self) -> list[tuple[str, str]]:
        """(outer, inner) pairs where one repo sits inside another's working tree."""
        out = []
        for p in self.entries:
            for a in paths.ancestors(p):
                if a in self.entries:
                    out.append((a, p))
        return sorted(out)

    def content_hash(self) -> str:
        """Hash of what the tree says, ignoring revision and hint."""
        body = json.dumps(
            {"entries": [e.to_json() for _, e in sorted(self.entries.items())],
             "folders": sorted(self.minimal_folders()),
             "favorites": self.favorites},
            sort_keys=True,
        )
        return hashlib.sha256(body.encode()).hexdigest()

    def minimal_folders(self) -> set[str]:
        """Listed folders minus those implied by an entry or a deeper folder."""
        implied = set()
        for p in list(self.entries) + list(self.folders):
            implied.update(paths.ancestors(p))
        return {f for f in self.folders if f not in implied and f not in self.entries}

    # ---- edits (in place) ---------------------------------------------

    def add_folder(self, path: str) -> None:
        paths.check(path)
        self._refuse_inside_entry(path)
        if path in self.entries:
            raise TreeError(f"{path} is a repo")
        self.folders.add(path)

    def place(self, path: str, remote: str, branch: str | None = None) -> Entry:
        paths.check(path)
        if path in self.entries:
            raise TreeError(f"{path} already holds a repo")
        if path in self.all_folders():
            raise TreeError(f"{path} is a folder of the tree")
        self._refuse_inside_entry(path)
        entry = Entry(path, remote, branch)
        self.entries[path] = entry
        return entry

    def remove(self, path: str) -> None:
        """Drop an entry, or a folder with everything below it. The parent
        folder stays even if this was all it held."""
        keep = self._parent_keeper(path)
        if path in self.entries:
            del self.entries[path]
        elif path in self.all_folders():
            for p in [p for p in self.entries if paths.is_within(p, path)]:
                del self.entries[p]
            self.folders = {f for f in self.folders if not paths.is_within(f, path)}
        else:
            raise TreeError(f"{path} is not in the tree")
        keep()

    def move(self, old: str, new: str) -> None:
        """Rename an entry or a folder (with everything below it)."""
        paths.check(new)
        if old == new:
            return
        if paths.is_within(new, old):
            raise TreeError(f"cannot move {old} into itself")
        if new in self.entries or new in self.all_folders():
            raise TreeError(f"{new} already exists in the tree")
        keep = self._parent_keeper(old)
        try:
            self._move(old, new)
            self.rebase_favorites(old, new)
        finally:
            keep()

    # ---- favorites ------------------------------------------------------

    def add_favorite(self, path: str) -> bool:
        """Star *path*, last in the list. False if it already was."""
        paths.check(path)
        if path in self.favorites:
            return False
        self.favorites.append(path)
        return True

    def remove_favorite(self, path: str) -> bool:
        if path not in self.favorites:
            return False
        self.favorites.remove(path)
        return True

    def move_favorite(self, path: str, index: int) -> bool:
        """Put *path* at *index* of the list (clamped)."""
        if path not in self.favorites:
            return False
        rest = [f for f in self.favorites if f != path]
        index = max(0, min(index, len(rest)))
        new = rest[:index] + [path] + rest[index:]
        if new == self.favorites:
            return False
        self.favorites = new
        return True

    def rebase_favorites(self, old: str, new: str) -> bool:
        """A folder moved: favorites at or below it follow. True if any did."""
        out, changed = [], False
        for f in self.favorites:
            if paths.is_within(f, old):
                f, changed = paths.rebase(f, old, new), True
            if f not in out:
                out.append(f)
        self.favorites = out
        return changed

    def drop_favorites(self, path: str) -> bool:
        """*path* is gone for good (the user deleted it): so are favorites at
        or below it. True if any were."""
        keep = [f for f in self.favorites if not paths.is_within(f, path)]
        changed = keep != self.favorites
        self.favorites = keep
        return changed

    def _move(self, old: str, new: str) -> None:
        if old in self.entries:
            self._refuse_inside_entry(new)
            e = self.entries.pop(old)
            self.entries[new] = replace(e, path=new)
            return
        if old not in self.all_folders():
            raise TreeError(f"{old} is not in the tree")
        self._refuse_inside_entry(new)
        moved = {p: e for p, e in self.entries.items() if paths.is_within(p, old)}
        for p in moved:
            del self.entries[p]
        for p, e in moved.items():
            np = paths.rebase(p, old, new)
            self.entries[np] = replace(e, path=np)
        self.folders = {paths.rebase(f, old, new) if paths.is_within(f, old) else f
                        for f in self.folders}
        # An empty folder that was implied only by what moved keeps existing.
        if not any(paths.is_within(f, new) for f in self.folders) and not moved:
            self.folders.add(new)

    def _parent_keeper(self, path: str):
        """Callable that re-lists *path*'s parent if an edit left it implied by
        nothing: removing the last repo of a category keeps the category."""
        parent = paths.parent(path)

        def keep() -> None:
            if parent and parent not in self.all_folders() and parent not in self.entries:
                self.folders.add(parent)
        return keep

    def _refuse_inside_entry(self, path: str) -> None:
        for a in paths.ancestors(path):
            if a in self.entries:
                raise TreeError(f"{path} is inside the repo {a}")

    # ---- revisions -----------------------------------------------------

    def stamp(self, machine_name: str) -> None:
        """Give the tree a new revision whose parent is the current one."""
        self.revision = Revision(
            id=uuid.uuid4().hex,
            parent=self.revision.id if self.revision else None,
            at=datetime.now(UTC).replace(microsecond=0).isoformat(),
            by=machine_name,
        )

    def copy(self) -> Tree:
        return Tree(dict(self.entries), set(self.folders), self.root_hint, self.revision,
                    list(self.favorites))

    # ---- JSON ----------------------------------------------------------

    def to_json(self) -> dict:
        return {
            "format": FORMAT,
            "version": VERSION,
            "revision": self.revision.to_json() if self.revision else None,
            "root_hint": self.root_hint,
            "folders": sorted(self.minimal_folders()),
            "entries": [e.to_json() for _, e in sorted(self.entries.items())],
            "favorites": list(self.favorites),
        }

    def dumps(self) -> str:
        return json.dumps(self.to_json(), indent=2, ensure_ascii=False) + "\n"

    @classmethod
    def from_json(cls, data: object) -> Tree:
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            raise TreeError("not an Arboretum tree")
        version = data.get("version")
        if not isinstance(version, int) or version > VERSION:
            raise TreeError(f"tree format version {version!r} is newer than this app")
        t = cls(root_hint=data.get("root_hint") or None)
        rev = data.get("revision")
        if isinstance(rev, dict) and rev.get("id"):
            t.revision = Revision(str(rev["id"]), rev.get("parent"), str(rev.get("at", "")),
                                  str(rev.get("by", "")))
        try:
            for raw in data.get("entries") or []:
                path = paths.check(raw["path"])
                remote = raw["remote"]
                if not isinstance(remote, str) or not remote.strip():
                    raise TreeError(f"{path}: empty remote")
                if path in t.entries:
                    raise TreeError(f"{path}: listed twice")
                t.entries[path] = Entry(path, remotes.redact(remote.strip()),
                                        raw.get("branch") or None)
            for f in data.get("folders") or []:
                t.folders.add(paths.check(f))
            # Older files have none; a bad one is skipped, not fatal: a star
            # is not worth refusing a whole tree over.
            for f in data.get("favorites") or []:
                try:
                    if isinstance(f, str) and paths.check(f) not in t.favorites:
                        t.favorites.append(f)
                except paths.PathError:
                    pass
        except (KeyError, TypeError) as exc:
            raise TreeError(f"malformed tree: {exc}") from exc
        except paths.PathError as exc:
            raise TreeError(str(exc)) from exc
        for f in t.folders:
            t._refuse_inside_entry(f)
            if f in t.entries:
                raise TreeError(f"{f} is listed as both a repo and a folder")
        for p in t.entries:
            # A repo's own files could steer a nested path anywhere (symlinks).
            t._refuse_inside_entry(p)
        return t

    @classmethod
    def loads(cls, text: str) -> Tree:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise TreeError(f"not valid JSON: {exc}") from exc
        return cls.from_json(data)


# ---- comparing trees ---------------------------------------------------

@dataclass
class Changes:
    added: list[Entry] = field(default_factory=list)
    removed: list[Entry] = field(default_factory=list)
    moved: list[tuple[Entry, Entry]] = field(default_factory=list)      # (old, new)
    remote_changed: list[tuple[Entry, Entry]] = field(default_factory=list)
    folders_added: list[str] = field(default_factory=list)
    folders_removed: list[str] = field(default_factory=list)

    def empty(self) -> bool:
        return not any((self.added, self.removed, self.moved, self.remote_changed,
                        self.folders_added, self.folders_removed))


def diff(old: Tree, new: Tree) -> Changes:
    """What changed from *old* to *new*. A path that disappeared and a path that
    appeared with the same remote is a move."""
    ch = Changes()
    gone = [old.entries[p] for p in sorted(old.entries) if p not in new.entries]
    came = [new.entries[p] for p in sorted(new.entries) if p not in old.entries]
    came_by_key: dict[str, list[Entry]] = {}
    for e in came:
        came_by_key.setdefault(remotes.key(e.remote), []).append(e)
    for e in gone:
        candidates = came_by_key.get(remotes.key(e.remote))
        if candidates:
            target = candidates.pop(0)
            ch.moved.append((e, target))
            came.remove(target)
        else:
            ch.removed.append(e)
    ch.added = came
    for p in sorted(set(old.entries) & set(new.entries)):
        a, b = old.entries[p], new.entries[p]
        if not remotes.same(a.remote, b.remote) or a.branch != b.branch:
            ch.remote_changed.append((a, b))
    of, nf = old.all_folders(), new.all_folders()
    ch.folders_added = sorted(nf - of)
    ch.folders_removed = sorted(of - nf)
    return ch


@dataclass
class MergeConflict:
    path: str
    ours: Entry | None
    theirs: Entry | None


def merge3(base: Tree | None, ours: Tree, theirs: Tree) -> tuple[Tree, list[MergeConflict]]:
    """Entry-level three-way merge. Non-overlapping changes merge silently; the
    same path changed differently on both sides keeps ours and is reported."""
    base = base or Tree()
    merged = Tree(root_hint=ours.root_hint or theirs.root_hint)
    conflicts: list[MergeConflict] = []
    for p in sorted(set(base.entries) | set(ours.entries) | set(theirs.entries)):
        b, o, t = base.entries.get(p), ours.entries.get(p), theirs.entries.get(p)
        if o == t:
            result = o
        elif o == b:
            result = t
        elif t == b:
            result = o
        else:
            conflicts.append(MergeConflict(p, o, t))
            result = o
        if result is not None:
            merged.entries[p] = result
    bf, of, tf = base.all_folders(), ours.all_folders(), theirs.all_folders()
    folders = (of & tf) | (of - bf) | (tf - bf)
    # A folder only survives if no entry swallowed it.
    merged.folders = {f for f in folders
                      if f not in merged.entries
                      and not any(a in merged.entries for a in paths.ancestors(f))}
    merged.favorites = merge_favorites(base.favorites, ours.favorites, theirs.favorites)
    return merged, conflicts


def merge_favorites(base: list[str], ours: list[str], theirs: list[str]) -> list[str]:
    """A star added on either side stays, one removed on either side goes;
    our order first, their new ones after it in their order."""
    b, o, t = set(base), set(ours), set(theirs)
    keep = (o & t) | (o - b) | (t - b)
    out = [f for f in ours if f in keep]
    out += [f for f in theirs if f in keep and f not in out]
    return out
