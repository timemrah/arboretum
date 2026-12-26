"""One machine's Arboretum: config + active tree + state, and the operations
the CLI and the GUI share. The GUI must not need logic that lives elsewhere.
"""

from __future__ import annotations

import base64
import os
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from arboretum import (
    agents,
    auth,
    config,
    disk,
    engine,
    github,
    gitops,
    levels,
    paths,
    progress,
    quota,
    remotes,
    scanner,
    system,
    textfile,
    trash,
)
from arboretum.auth import Auth
from arboretum.config import Config, State
from arboretum.disk import DiskReport, DiskState
from arboretum.engine import Result
from arboretum.levels import Effective, Level
from arboretum.progress import Progress
from arboretum.syncrules import Mode, RepoStatus, mode_for
from arboretum.tree import Entry, MergeConflict, Tree, TreeError, diff, merge3
from arboretum.treestore import FileStore


class OpError(Exception):
    """An operation refused to run; the message says why."""


class NeedsConfirmation(OpError):
    """Refused because it would risk work; repeat with force=True to proceed."""

    def __init__(self, message: str, warnings: list[str]):
        super().__init__(message)
        self.warnings = warnings


@dataclass
class StatusRow:
    path: str
    state: DiskState
    effective: Effective
    repo: RepoStatus | None = None
    error: str | None = None


@dataclass
class Favorite:
    path: str
    present: bool       # the folder is on this computer


@dataclass
class PublishPlan:
    """What "Publish to GitHub" would upload from one folder (D46)."""
    path: str
    files: int = 0
    size: int = 0
    too_big: list[str] = field(default_factory=list)   # over GitHub's 100 MB file limit
    has_git: bool = False           # already a git repo (without a remote)
    has_commits: bool = False
    nested: list[str] = field(default_factory=list)    # git repos inside: git would not upload them


GITHUB_FILE_LIMIT = 100 * 1024 * 1024
_REPO_NAME = re.compile(r"[A-Za-z0-9._-]{1,100}")


def valid_repo_name(name: str) -> bool:
    return bool(_REPO_NAME.fullmatch(name)) and name not in (".", "..") and not name.endswith(".git")


_TR = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def suggest_repo_name(folder: str) -> str:
    """A GitHub-safe name from a folder name: "Arzu Şanlı" -> "Arzu-Sanli"."""
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", folder.translate(_TR)).strip("-.")
    name = name.removesuffix(".git")[:100]
    return name if valid_repo_name(name) else "repo"


@dataclass
class RepoRow:
    """A repo for the repos panel and where the tree already has it (D23, D36)."""
    repo: github.RemoteRepo
    placed: list[str] = field(default_factory=list)


@dataclass
class ImportReport:
    root: Path
    first: bool
    added_from_disk: list[str] = field(default_factory=list)
    duplicates: list[tuple[str, str]] = field(default_factory=list)   # (disk path, tree path)
    conflicts: list[MergeConflict] = field(default_factory=list)
    disk: DiskReport = field(default_factory=DiskReport)


def _root_hint(root: Path) -> str:
    home = os.path.expanduser("~")
    r = str(root)
    return "~" + r[len(home):] if r.startswith(home + os.sep) else r


def check_root(root: Path | str) -> Path:
    """A root the app may manage. Refuses the filesystem root, the home folder
    itself and system folders: a mistyped root or a tree file's suggestion must
    not turn the whole home or system into the tree."""
    r = Path(os.path.abspath(os.path.expanduser(str(root))))
    real = os.path.realpath(r)
    home = os.path.realpath(os.path.expanduser("~"))
    if system.is_drive_root(real) or system.same_path(real, home):
        raise OpError(f"{r} cannot be the root; choose a folder for projects inside it")
    if any(system.same_or_inside(real, os.path.realpath(s)) for s in system.system_dirs()):
        raise OpError(f"{r} is a system folder")
    return r


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


class Workspace:
    def __init__(self, cfg: Config, tree: Tree, state: State,
                 trash_fn: Callable[[Path], None] | None = None, auth_: Auth | None = None):
        self.cfg = cfg
        self.tree = tree
        self.state = state
        self.trash = trash_fn or trash.trash
        self.auth = auth_ or Auth()

    @classmethod
    def load(cls) -> Workspace:
        return cls(Config.load(), config.load_tree() or Tree(), State.load())

    @staticmethod
    def quota(agent: str) -> quota.Quota:
        """How much of a coding agent's plan is used (D113)."""
        return quota.read(agent)

    @staticmethod
    def opened_agents(marks: list[str]) -> list[agents.Child]:
        """Sessions that agents in the marked terminals opened (D119)."""
        return agents.scan(marks)

    # ---- basics --------------------------------------------------------

    @property
    def root(self) -> Path:
        if not self.cfg.root:
            raise OpError("no root folder yet: run 'arboretum init <folder>' or import a tree")
        return Path(self.cfg.root)

    def save(self, stamp: bool = True) -> None:
        if stamp:
            self.tree.stamp(self.cfg.machine_name)
        config.save_tree(self.tree)
        self.cfg.save()
        self.state.save()

    def tree_path(self, arg: str) -> str:
        """CLI/GUI argument to tree path: "", ".", "/" mean the root; an
        absolute filesystem path must lie inside the root."""
        if arg in ("", ".", "/"):
            return ""
        if os.path.isabs(arg):
            try:
                rel = os.path.relpath(os.path.realpath(arg), os.path.realpath(self.root))
            except ValueError:      # Windows: another drive
                rel = ".."
            if rel == ".":
                return ""
            if rel == ".." or rel.startswith(".." + os.sep):
                raise OpError(f"{arg} is outside the root {self.root}")
            arg = rel.replace(os.sep, "/")
        try:
            return paths.check(arg.strip("/"))
        except paths.PathError as exc:
            raise OpError(str(exc)) from exc

    def _check_allowed(self, path: str) -> None:
        if any(paths.is_within(path, x) for x in self.cfg.exclude):
            raise OpError(f"{path} is off-limits on this machine")

    def _abs(self, path: str, allow_final_symlink: bool = False) -> Path:
        try:
            return disk.safe_path(self.root, path, allow_final_symlink)
        except disk.UnsafePath as exc:
            raise OpError(str(exc)) from exc

    def _file_path(self, path: str) -> Path:
        try:
            paths.check(path)
        except paths.PathError as exc:
            raise OpError(str(exc)) from exc
        self._check_allowed(path)
        return self._abs(path)

    def open_media(self, path: str) -> tuple[Path, str] | None:
        suffix = Path(path).suffix.lower()
        if suffix in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff",
                      ".svg", ".ico", ".avif", ".heic", ".heif"}:
            kind = "image"
        elif suffix in {".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".ogv", ".mpg", ".mpeg"}:
            kind = "video"
        else:
            return None
        target = self._file_path(path)
        return (target, kind) if target.is_file() else None

    def preview_image(self, doc: textfile.Document, path: str, limit: int) -> str | None:
        """Embed only bounded, local image data, never a file system URL."""
        if not self.cfg.root or doc.root != self.root or limit <= 0:
            return None
        mime = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".gif": "gif",
                ".webp": "webp", ".svg": "svg+xml", ".avif": "avif"}.get(Path(path).suffix.lower())
        if not mime:
            return None
        try:
            target = self._file_path(path)
            if not target.is_file() or target.stat().st_size > limit:
                return None
            with target.open("rb") as stream:
                data = stream.read(limit + 1)
        except (OpError, OSError):
            return None
        if len(data) > limit:
            return None
        return f"data:image/{mime};base64," + base64.b64encode(data).decode("ascii")

    def open_document(self, path: str) -> textfile.Document | None:
        data = textfile.read_bytes(self._file_path(path))
        return textfile.Document(self.root, path, data) if data is not None else None

    def save_document(self, doc: textfile.Document, text: str) -> textfile.Document:
        if self.root != doc.root:
            raise textfile.FileChanged
        data = doc.encode(text)
        textfile.replace(self._file_path(doc.path), doc.original, data)
        return textfile.Document(doc.root, doc.path, data)

    def effective(self, path: str) -> Effective:
        return levels.resolve(self.cfg.levels, path)

    def entries(self, base: str = "") -> list[Entry]:
        return [e for e in self.tree.entries_within(base)
                if not any(paths.is_within(e.path, x) for x in self.cfg.exclude)]

    def _targets(self, targets: list[str]) -> list[Entry]:
        self.root  # noqa: B018 - raises OpError when there is no root yet
        seen: dict[str, Entry] = {}
        for t in targets or [""]:
            base = self.tree_path(t)
            found = self.entries(base)
            if not found and base and base not in self.tree.all_folders():
                raise OpError(f"{base} is not in the tree")
            for e in found:
                seen[e.path] = e
        return list(seen.values())

    # ---- setting up ----------------------------------------------------

    def add_excluded(self, exclude: list[str]) -> None:
        """Root-relative folders this machine never reads (off-limits)."""
        for x in exclude:
            try:
                x = paths.check(x.strip("/"))
            except paths.PathError as exc:
                raise OpError(str(exc)) from exc
            if x not in self.cfg.exclude:
                self.cfg.exclude.append(x)

    def init(self, root: Path, exclude: list[str] = ()
             ) -> tuple[scanner.Adoption, scanner.ScanResult, DiskReport]:
        root = check_root(root)
        if self.cfg.root and Path(self.cfg.root) != root:
            raise OpError(f"this machine already uses {self.cfg.root} as its root")
        self.add_excluded(list(exclude))
        self.cfg.root = str(root)
        root.mkdir(parents=True, exist_ok=True)
        adoption, result = self._scan_into_tree()
        rep = disk.ensure_tree(root, self.tree, self.cfg.exclude)
        self.save()
        return adoption, result, rep

    def _scan_into_tree(self) -> tuple[scanner.Adoption, scanner.ScanResult]:
        result = scanner.scan(self.root, self.cfg.exclude, self.state.orphans)
        if self.tree.root_hint is None:
            self.tree.root_hint = _root_hint(self.root)
        adoption = scanner.adopt(self.tree, result.tree)
        return adoption, result

    # ---- changing the root (maintainer, 2026-12-06, D45) ---------------

    def change_root_carry(self, root: Path, exclude: list[str] = ()) -> ImportReport:
        """Build the current tree in another root, as an import on a new
        machine would: folders created, repos as empty folders, repos already
        there recognised. Levels are kept (they are tree paths)."""
        def go():
            new = self._leave_root(root)
            incoming, self.tree = self.tree.copy(), Tree()
            incoming.root_hint = None
            self.add_excluded(list(exclude))
            report = self._import_tree(incoming, new, frozenset())
            self.tree.root_hint = _root_hint(new)
            self.save(stamp=False)
            return report
        return self._switching(go)

    def change_root_fresh(self, root: Path, exclude: list[str] = ()
                          ) -> tuple[scanner.Adoption, scanner.ScanResult, DiskReport]:
        """Forget the current tree and build a new one from another root."""
        def go():
            new = self._leave_root(root)
            self.tree = Tree()
            self.cfg.levels = {}
            config.clear_base()
            return self.init(new, exclude)
        return self._switching(go)

    def _leave_root(self, root: Path) -> Path:
        new = check_root(root)
        if self.cfg.root and Path(self.cfg.root) == new:
            raise OpError(f"{new} is already the root")
        self.backup_tree()
        # The old root's exclusions, orphans and last results describe that
        # folder, not the new one. Nothing in the old root is touched.
        self.cfg.root = None
        self.cfg.exclude = []
        self.state.orphans = []
        self.state.last_sync = {}
        return new

    def _switching(self, fn):
        """Run a root change; on failure put the in-memory state back so the
        app keeps working on the old root."""
        saved = (self.cfg.root, list(self.cfg.exclude), dict(self.cfg.levels), self.tree,
                 list(self.state.orphans), dict(self.state.last_sync))
        try:
            return fn()
        except BaseException:
            (self.cfg.root, self.cfg.exclude, self.cfg.levels, self.tree,
             self.state.orphans, self.state.last_sync) = saved
            raise

    def backup_tree(self) -> Path | None:
        """Keep a copy of the tree in the state dir before it is replaced."""
        if not self.tree.entries and not self.tree.folders:
            return None
        tree = self.tree.copy()
        if tree.revision is None:
            tree.stamp(self.cfg.machine_name)
        folder = config.state_dir() / "backups"
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        path, n = folder / f"tree-{stamp}.arboretum", 1
        while path.exists():
            n += 1
            path = folder / f"tree-{stamp}-{n}.arboretum"
        FileStore(path).save(tree)
        return path

    def scan(self) -> tuple[scanner.Adoption, scanner.ScanResult]:
        adoption, result = self._scan_into_tree()
        changed = adoption.added or adoption.folders_added
        self.save(stamp=bool(changed))
        return adoption, result

    # ---- editing the tree (this machine's user acts) ------------------

    def mkdir(self, path: str) -> None:
        """A tree folder; inside a fetched repo a plain folder of that repo."""
        path = self.tree_path(path)
        self._check_allowed(path)
        holder = self.tree.entry_containing(path)
        if holder is not None:
            if holder.path == path or disk.probe(self.root, holder) != DiskState.FETCHED:
                raise OpError(f"{path}: cannot create a folder here before {holder.path} is fetched")
            p = self._abs(path)
            if p.exists():
                raise OpError(f"{path} already exists")
            p.mkdir(parents=True)
            return
        try:
            self.tree.add_folder(path)
        except TreeError as exc:
            raise OpError(str(exc)) from exc
        p = self._abs(path)
        if p.exists() and not p.is_dir():
            raise OpError(f"{path}: a file is in the way")
        p.mkdir(parents=True, exist_ok=True)
        self.save()

    def place(self, remote: str, folder: str = "", name: str | None = None,
              branch: str | None = None) -> Entry:
        """Assign a remote repo to a folder (D23). Creates an empty folder; no clone."""
        folder = self.tree_path(folder)
        if folder and self.tree.entry_containing(folder):
            raise OpError(f"{folder} is inside a repo")
        path = paths.join(folder, name or remotes.repo_name(remote))
        self._check_allowed(path)
        try:
            paths.check(path)
        except paths.PathError as exc:
            raise OpError(str(exc)) from exc
        elsewhere = [e.path for e in self.tree.find_remote(remote)]
        if elsewhere:
            raise OpError(f"this repo is already placed at {elsewhere[0]}")
        entry = Entry(path, remotes.redact(remote.strip()), branch)
        state = disk.probe(self.root, entry)
        if state not in (DiskState.MISSING, DiskState.PLACEHOLDER, DiskState.FETCHED):
            raise OpError(f"{path}: something else is already there ({state.value})")
        try:
            self.tree.place(path, entry.remote, branch)
        except TreeError as exc:
            raise OpError(str(exc)) from exc
        self._abs(path).mkdir(parents=True, exist_ok=True)
        self.save()
        return entry

    def move(self, src: str, dst: str) -> str:
        """Rename or move a tree item or any path inside the root. If *dst* is
        an existing folder that is not a placeholder, *src* goes into it."""
        src, dst = self.tree_path(src), self.tree_path(dst)
        if not src:
            raise OpError("cannot move the root")
        dst_abs = self._abs(dst)
        if dst_abs.is_dir() and dst not in self.tree.entries and not self._is_placeholder_dir(dst):
            dst = paths.join(dst, paths.name(src))
            dst_abs = self._abs(dst)
        self._check_allowed(src)
        self._check_allowed(dst)
        if paths.is_within(dst, src):
            raise OpError("cannot move a folder into itself")
        holder = self.tree.entry_containing(dst)
        if holder and holder.path != dst and disk.probe(self.root, holder) != DiskState.FETCHED:
            raise OpError(f"{dst} would be inside the placeholder {holder.path}")
        src_abs = self._abs(src, allow_final_symlink=True)
        if dst_abs.exists() and (not dst_abs.is_dir() or any(dst_abs.iterdir())):
            raise OpError(f"{dst} already exists")
        in_tree = src in self.tree.entries or src in self.tree.all_folders()
        if in_tree:
            try:
                self.tree.move(src, dst)
            except TreeError as exc:
                raise OpError(str(exc)) from exc
        elif not src_abs.exists():
            raise OpError(f"{src} does not exist")
        if src_abs.exists() or system.is_link(src_abs):
            disk._rename(src_abs, dst_abs)
        self.cfg.levels = levels.rebase_keys(self.cfg.levels, src, dst)
        self.state.orphans = sorted(paths.rebase(o, src, dst) if paths.is_within(o, src) else o
                                    for o in self.state.orphans)
        # Tree.move rebased the stars of tree items; a plain folder's here.
        starred = not in_tree and self.tree.rebase_favorites(src, dst)
        self.save(stamp=in_tree or starred)
        return dst

    def _is_placeholder_dir(self, path: str) -> bool:
        e = self.tree.entries.get(path)
        return bool(e) and disk.probe(self.root, e) == DiskState.PLACEHOLDER

    def risks(self, entry: Entry) -> list[str]:
        """Reasons why throwing away this repo's folder would lose work."""
        state = disk.probe(self.root, entry)
        if state == DiskState.FETCHED:
            repo = self.root / entry.path
            out = []
            st = gitops.status(repo)
            if st.has_local_edits:
                out.append(f"{entry.path}: uncommitted changes")
            n = gitops.unpushed_count(repo)
            if n:
                out.append(f"{entry.path}: {n} commit(s) not pushed")
            if st.in_progress:
                out.append(f"{entry.path}: {st.in_progress} in progress")
            return out
        if state in (DiskState.NOT_EMPTY, DiskState.WRONG_ORIGIN):
            return [f"{entry.path}: folder holds files that are not this repo"]
        return []

    def remove(self, path: str, from_tree: bool = False, force: bool = False) -> list[str]:
        """D35. from_tree=False: free this machine only (fetched repos go to the
        trash, placeholders stay). from_tree=True: drop from the tree; local
        folders go to the trash. Returns what was done."""
        path = self.tree_path(path)
        if not path:
            raise OpError("cannot remove the root")
        self._check_allowed(path)
        done: list[str] = []
        abs_path = self._abs(path, allow_final_symlink=True)
        is_entry = path in self.tree.entries
        is_folder = path in self.tree.all_folders()
        if not is_entry and not is_folder:
            if not abs_path.exists() and not system.is_link(abs_path):
                raise OpError(f"{path} does not exist")
            self.trash(abs_path)
            self.state.orphans = [o for o in self.state.orphans if not paths.is_within(o, path)]
            self.save(stamp=self.tree.drop_favorites(path))
            return [f"trashed {path}"]
        affected = self.entries(path)
        warnings = [w for e in affected for w in self.risks(e)]
        if from_tree and is_folder:
            extra = self._non_tree_content(path)
            if extra:
                warnings.append(f"{path}: also holds {len(extra)} item(s) that are not repos")
        if warnings and not force:
            raise NeedsConfirmation("this would throw away work", warnings)
        if from_tree:
            if abs_path.exists():
                if is_entry and disk.probe(self.root, self.tree.entries[path]) == DiskState.PLACEHOLDER:
                    abs_path.rmdir()
                elif is_folder and not any(abs_path.iterdir()):
                    abs_path.rmdir()
                else:
                    self.trash(abs_path)
                    done.append(f"trashed {path}")
            self.tree.remove(path)
            self.tree.drop_favorites(path)
            self.cfg.levels = levels.drop_keys(self.cfg.levels, path)
            self.state.orphans = [o for o in self.state.orphans if not paths.is_within(o, path)]
            done.append(f"removed {path} from the tree")
            self.save()
            return done
        for e in affected:
            state = disk.probe(self.root, e)
            if state in (DiskState.PLACEHOLDER, DiskState.MISSING):
                continue
            target = self._abs(e.path)
            self.trash(target)
            target.mkdir(parents=True, exist_ok=True)
            done.append(f"trashed local copy of {e.path}")
        self.save(stamp=False)
        return done or ["nothing to free"]

    def _non_tree_content(self, folder: str) -> list[str]:
        """Items under *folder* on disk that are neither tree folders nor entries."""
        out = []
        base = self.root / folder
        if not base.is_dir():
            return out
        tree_dirs = self.tree.all_folders() | set(self.tree.entries)
        stack = [folder]
        while stack:
            rel = stack.pop()
            try:
                children = list((self.root / rel).iterdir())
            except OSError:
                continue
            for c in children:
                crel = paths.join(rel, c.name)
                if crel in self.tree.entries:
                    continue
                if crel in tree_dirs and c.is_dir() and not system.is_link(c):
                    stack.append(crel)
                else:
                    out.append(crel)
        return out

    def relocate(self, src: str, dst: str, force: bool = False) -> None:
        """Move a repo that sits outside its tree position into place (D31)."""
        src, dst = self.tree_path(src), self.tree_path(dst)
        entry = self.tree.entries.get(dst)
        if entry is None:
            raise OpError(f"{dst} is not a repo of the tree")
        src_abs = self._abs(src)
        if not gitops.is_repo(src_abs):
            raise OpError(f"{src} is not a repository")
        origin = gitops.origin_url(src_abs) or ""
        if not remotes.same(origin, entry.remote):
            raise OpError(f"{src} is a different repository than {dst}")
        if disk.probe(self.root, entry) not in (DiskState.MISSING, DiskState.PLACEHOLDER):
            raise OpError(f"{dst} is not empty")
        if not force and not disk.is_clean(src_abs):
            raise NeedsConfirmation("repo has uncommitted changes", [f"{src}: uncommitted changes"])
        disk._rename(src_abs, self._abs(dst))
        self.state.orphans = [o for o in self.state.orphans if o != src]
        self.save(stamp=False)

    # ---- favorites (D77) -----------------------------------------------

    def favorites(self) -> list[Favorite]:
        """The starred folders in their order, without the off-limits ones;
        *present* says whether the folder is on this computer."""
        out = []
        for f in self.tree.favorites:
            if any(paths.is_within(f, x) for x in self.cfg.exclude):
                continue
            try:
                present = self._abs(f).is_dir()
            except OpError:
                present = False
            out.append(Favorite(f, present))
        return out

    def is_favorite(self, path: str) -> bool:
        return path in self.tree.favorites

    def set_favorite(self, path: str, on: bool) -> None:
        path = self.tree_path(path)
        if not path:
            raise OpError("the root cannot be a favorite")
        self._check_allowed(path)
        if on:
            try:
                changed = self.tree.add_favorite(path)
            except paths.PathError as exc:
                raise OpError(str(exc)) from exc
        else:
            changed = self.tree.remove_favorite(path)
        if changed:
            self.save()

    def move_favorite(self, path: str, index: int) -> None:
        if self.tree.move_favorite(path, index):
            self.save()

    # ---- sync levels ---------------------------------------------------

    def set_intervals(self, check: int | None = None, sync: int | None = None) -> None:
        """How often the remotes are looked at and automatic sync runs, in
        minutes (D63)."""
        for value in (check, sync):
            if value is not None and not config.valid_interval(value):
                raise OpError(f"an interval must be {config.INTERVAL_MIN} to {config.INTERVAL_MAX} minutes")
        if check is not None:
            self.cfg.check_interval_minutes = check
        if sync is not None:
            self.cfg.sync_interval_minutes = sync
        self.cfg.save()

    def set_level(self, path: str, level: str | None = None, clear: bool = False) -> Effective:
        path = self.tree_path(path)
        if path and path not in self.tree.entries and path not in self.tree.all_folders():
            raise OpError(f"{path} is not in the tree")
        if clear:
            self.cfg.levels.pop(path, None)
        else:
            s = dict(self.cfg.levels.get(path, {}))
            if level is not None:
                try:
                    s["level"] = Level.parse(level).label
                except ValueError as exc:
                    raise OpError(str(exc)) from exc
            self.cfg.levels[path] = s
        self.save(stamp=False)
        return self.effective(path)

    # ---- moving the tree between machines -----------------------------

    def export(self, file: Path) -> Path:
        if self.tree.revision is None:
            self.tree.stamp(self.cfg.machine_name)
        file = Path(file)
        if file.suffix != ".arboretum":
            file = file.with_name(file.name + ".arboretum")
        FileStore(file).save(self.tree)
        config.save_base(self.tree)
        self.save(stamp=False)
        return file

    def import_(self, file: Path, root: Path | None = None,
                confirmed_moves: set[str] = frozenset()) -> ImportReport:
        try:
            incoming = FileStore(Path(file)).load()
        except TreeError as exc:
            raise OpError(f"{file}: {exc}") from exc
        if incoming is None:
            raise OpError(f"{file} not found")
        return self._import_tree(incoming, root, confirmed_moves)

    def _import_tree(self, incoming: Tree, root: Path | None,
                     confirmed_moves: set[str]) -> ImportReport:
        if not self.cfg.root:
            # The tree file's root_hint is only a suggestion shown to the user;
            # the root is always chosen on this machine.
            if root is None:
                hint = f" (the file suggests {incoming.root_hint})" if incoming.root_hint else ""
                raise OpError(f"choose the root folder for this machine{hint}")
            self.cfg.root = str(check_root(root))
        elif root and str(check_root(root)) != self.cfg.root:
            raise OpError(f"this machine already uses {self.cfg.root} as its root")
        r = self.root
        r.mkdir(parents=True, exist_ok=True)
        first = not self.tree.entries and not self.tree.folders
        report = ImportReport(root=r, first=first)
        if first:
            merged = incoming.copy()
            scanned = scanner.scan(r, self.cfg.exclude, self.state.orphans)
            adoption = scanner.adopt(merged, scanned.tree)
            report.added_from_disk = adoption.added
            report.duplicates = adoption.duplicates
            report.disk = disk.ensure_tree(r, merged, self.cfg.exclude)
        else:
            merged, report.conflicts = merge3(config.load_base(), self.tree, incoming)
            changes = diff(self.tree, merged)
            report.disk = disk.apply_changes(r, changes, merged, self.cfg.exclude, confirmed_moves)
            for old, new in changes.moved:
                self.cfg.levels = levels.rebase_keys(self.cfg.levels, old.path, new.path)
            for o in report.disk.orphaned:
                if o not in self.state.orphans:
                    self.state.orphans.append(o)
            report.duplicates = list(report.disk.needs_confirmation)
        same = merged.content_hash() == incoming.content_hash()
        merged.revision = incoming.revision
        merged.root_hint = incoming.root_hint or merged.root_hint
        self.tree = merged
        config.save_base(incoming)
        self.save(stamp=not same)
        return report

    # ---- looking and working ------------------------------------------

    def status(self, base: str = "", fetch: bool = False) -> list[StatusRow]:
        self.root  # noqa: B018 - raises OpError when there is no root yet
        base = self.tree_path(base)
        entries = self.entries(base)

        envs = {e.path: self.auth.git_env(e.remote) for e in entries} if fetch else {}

        def row(e: Entry) -> StatusRow:
            r = StatusRow(e.path, disk.probe(self.root, e), self.effective(e.path))
            if r.state == DiskState.FETCHED:
                try:
                    if fetch:
                        gitops.fetch(self.root / e.path, envs[e.path])
                    r.repo = gitops.status(self.root / e.path)
                except gitops.GitError as exc:
                    r.error = exc.output.splitlines()[-1] if exc.output else str(exc)
            return r

        if fetch:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=engine.WORKERS) as pool:
                return list(pool.map(row, entries))
        return [row(e) for e in entries]

    @staticmethod
    def _run_entries(entries: list[Entry], fn, report: progress.Reporter | None) -> list[Result]:
        """engine.run_parallel with progress: *fn(entry, report)* per entry; the
        events carry how many of the run are finished (D47)."""
        if report is None:
            return engine.run_parallel(lambda e: fn(e, None), entries)
        total, finished = len(entries), [0]
        lock = threading.Lock()

        def tell(p: Progress) -> None:
            with lock:
                p = Progress(p.step, p.path, finished[0], total, p.phase, p.percent, p.detail)
            try:
                report(p)
            except Exception:       # a broken display must not stop the run
                pass

        def one(e: Entry) -> Result:
            tell(Progress(progress.START, e.path))
            try:
                return fn(e, tell)
            finally:
                with lock:
                    finished[0] += 1
                tell(Progress(progress.FINISHED, e.path))
        return engine.run_parallel(one, entries)

    def get(self, targets: list[str], report: progress.Reporter | None = None,
            cancel: progress.Cancel | None = None) -> list[Result]:
        """*cancel*: stop asked by the user (D56); repos not reached are skipped."""
        entries = self._targets(targets)
        envs = self._envs(entries)
        results = self._run_entries(
            entries, lambda e, rep: engine.get(self.root, e, envs[e.path], rep, cancel), report)
        self._explain_not_found(results)
        self._record(results)
        return results

    def sync(self, targets: list[str] | None = None, auto: bool = False,
             mode: Mode = Mode.SYNC, message: str | None = None,
             report: progress.Reporter | None = None,
             cancel: progress.Cancel | None = None) -> list[Result]:
        """auto=True: the timer run: every downloaded entry whose automatic
        setting is on, in the mode that setting names (D33, D54).
        auto=False: Sync Now on the targets, in the *mode* the user picked,
        whatever the folders' automatic settings (D54). Downloaded repos only
        in both: downloading is Getir's job (D48)."""
        if auto:
            jobs = []
            for e in self.entries(""):
                m = mode_for(self.effective(e.path).level)
                if m is not None and self.downloaded(e):
                    jobs.append((e, m, None))
        else:
            jobs = [(e, mode, message) for e in self._targets(targets or []) if self.downloaded(e)]
        how = {e.path: (m, msg) for e, m, msg in jobs}
        entries = [e for e, _m, _msg in jobs]
        envs = self._envs(entries)
        results = self._run_entries(
            entries,
            lambda e, rep: engine.sync_repo(self.root, e, how[e.path][0], self.cfg.machine_name,
                                            envs[e.path], rep, how[e.path][1], cancel),
            report)
        self._explain_not_found(results)
        self._record(results)
        # Every downloaded repo fetched on the way: as good as a remote check
        # (D65), so the header does not call the remotes unchecked.
        if entries and not (cancel and cancel.cancelled) and \
                {e.path for e in entries} >= {e.path for e in self.entries("") if self.downloaded(e)}:
            self.state.last_check = _now()
            self.state.save()
        return results

    def check(self, skip_auto: bool = False, report: progress.Reporter | None = None,
              cancel: progress.Cancel | None = None) -> list[Result]:
        """Fetch every downloaded repo so its status shows what the remote
        has (D60). *skip_auto*: leave out repos whose automatic sync is on;
        the timer syncs those right after, which fetches anyway."""
        entries = [e for e in self.entries("") if self.downloaded(e)
                   and not (skip_auto and mode_for(self.effective(e.path).level))]
        envs = self._envs(entries)
        results = self._run_entries(
            entries, lambda e, rep: engine.check_repo(self.root, e, envs[e.path], rep, cancel), report)
        self._explain_not_found(results)
        for r in results:
            # The remote answers again: an earlier run's "could not reach it"
            # is over (D95).
            last = self.state.last_sync.get(r.path)
            if r.outcome == engine.OK and last and engine.unreachable(last.get("message")):
                del self.state.last_sync[r.path]
        self.state.last_check = _now()
        self.state.save()
        return results

    def repo_statuses(self, base: str = "") -> dict[str, RepoStatus]:
        """git status of every downloaded repo at or below *base*; local
        only, no network. Repos git cannot read are left out."""
        out = {}
        for e in self.entries(base):
            if disk.probe(self.root, e) == DiskState.FETCHED:
                try:
                    out[e.path] = gitops.status(self.root / e.path)
                except gitops.GitError:
                    pass
        return out

    def downloaded(self, entry: Entry) -> bool:
        """On disk in some form. A folder in a wrong state still counts: sync
        reports it instead of silently passing it over."""
        return disk.probe(self.root, entry) not in (DiskState.MISSING, DiskState.PLACEHOLDER)

    def _envs(self, entries: list[Entry]) -> dict[str, dict[str, str]]:
        # Resolved before the worker threads start: one keyring/gh lookup per host.
        return {e.path: self.auth.git_env(e.remote) for e in entries}

    def _explain_not_found(self, results: list[Result]) -> None:
        """GitHub answers "not found" for deleted repos and for private ones the
        login cannot see. With a login, the API tells which."""
        for r in results:
            if r.outcome != engine.ERROR or "not found" not in r.message.lower():
                continue
            e = self.tree.entries.get(r.path)
            k = remotes.key(e.remote) if e else ""
            if not k.startswith(auth.GITHUB + "/"):
                continue
            cred = self.auth.credential(auth.GITHUB)
            if cred is None:
                continue
            try:
                found = github.Client(cred.token).repo(k[len(auth.GITHUB) + 1:])
            except github.GitHubError:
                continue
            if found is None:
                r.message = engine.GONE
                r.needs_user = True

    # ---- GitHub (D32, D36) ---------------------------------------------

    def whoami(self, host: str = auth.GITHUB) -> tuple[github.User, str] | None:
        """(user, where the login comes from) or None when not logged in."""
        cred = self.auth.credential(host)
        if cred is None:
            return None
        try:
            return github.Client(cred.token).user(), cred.source
        except github.LoginRejected as exc:
            raise OpError(f"the {cred.source} login for {host} no longer works: "
                          "run 'arboretum login'") from exc
        except github.GitHubError as exc:
            raise OpError(str(exc)) from exc

    def login_with_token(self, token: str, host: str = auth.GITHUB) -> github.User:
        """Check a token (device flow or pasted) and keep it in the keyring."""
        token = token.strip()
        if not token or any(c.isspace() for c in token):
            raise OpError("that does not look like a token")
        try:
            user = github.Client(token).user()
        except github.LoginRejected as exc:
            raise OpError("GitHub rejected this token") from exc
        except github.GitHubError as exc:
            raise OpError(str(exc)) from exc
        try:
            self.auth.save(host, token)
        except auth.AuthError as exc:
            raise OpError(str(exc)) from exc
        return user

    def logout(self, host: str = auth.GITHUB) -> str | None:
        """Forget Arboretum's own login. Returns the source still in use
        afterwards (gh), if any; gh's own login is the user's business."""
        try:
            self.auth.forget(host)
        except auth.AuthError as exc:
            raise OpError(str(exc)) from exc
        try:
            config.clear_repo_cache()       # another account must not see this list
        except OSError:
            pass
        cred = self.auth.credential(host)
        return cred.source if cred else None

    def repos(self, forks: bool = False, archived: bool = False) -> list[RepoRow]:
        """The user's GitHub repos with the tree paths they are placed at.
        The list is kept for cached_repos (D57)."""
        cred = self.auth.credential(auth.GITHUB)
        if cred is None:
            raise OpError("not logged in to GitHub: run 'arboretum login'")
        try:
            found = github.Client(cred.token).repos()
        except github.LoginRejected as exc:
            raise OpError(f"the {cred.source} login for GitHub no longer works: "
                          "run 'arboretum login'") from exc
        except github.GitHubError as exc:
            raise OpError(str(exc)) from exc
        try:
            config.save_repo_cache([r.to_json() for r in found])
        except OSError:
            pass        # only the next start is slower
        return self._repo_rows(found, forks, archived)

    def cached_repos(self, forks: bool = False, archived: bool = False) -> list[RepoRow] | None:
        """The list from the last time repos() reached GitHub, at once and
        without the network (D57); None when there is none."""
        data = config.load_repo_cache()
        if data is None:
            return None
        try:
            found = [github.RemoteRepo.from_json(d) for d in data]
        except (TypeError, KeyError):
            return None
        return self._repo_rows(found, forks, archived)

    def _repo_rows(self, found: list[github.RemoteRepo], forks: bool, archived: bool) -> list[RepoRow]:
        placed: dict[str, list[str]] = {}
        for e in self.tree.entries.values():
            placed.setdefault(remotes.key(e.remote), []).append(e.path)
        rows = []
        for repo in found:
            where = sorted(placed.get(remotes.key(repo.clone_url), []))
            # A placed repo is always listed, even when it is a fork or archived.
            if not where and ((repo.fork and not forks) or (repo.archived and not archived)):
                continue
            rows.append(RepoRow(repo, where))
        return rows

    # ---- publishing a folder to GitHub (D46) ---------------------------

    def publish_plan(self, path: str, report: progress.Reporter | None = None) -> PublishPlan:
        path = self.tree_path(path)
        if not path:
            raise OpError("the root itself cannot become a repo")
        self._check_allowed(path)
        if path in self.tree.entries or self.tree.entry_containing(path):
            raise OpError(f"{path} is already a repo or inside one")
        below = [p for p in self.tree.entries if paths.is_within(p, path)]
        if below:
            raise OpError(f"{path} holds {len(below)} repo(s) of the tree; a repo cannot contain them")
        folder = self._abs(path)
        if not folder.is_dir():
            raise OpError(f"{path} is not a folder")
        plan = PublishPlan(path, has_git=gitops.is_repo(folder))
        if plan.has_git:
            if gitops.origin_url(folder):
                raise OpError(f"{path} is already linked to a remote repository")
            head = gitops.run(["rev-parse", "--verify", "-q", "HEAD"], cwd=folder, check=False)
            plan.has_commits = head.returncode == 0
        for dirpath, dirnames, filenames in os.walk(folder, followlinks=False):
            if ".git" in dirnames or ".git" in filenames:
                if Path(dirpath) != folder:
                    plan.nested.append(str(Path(dirpath).relative_to(folder)))
            dirnames[:] = [d for d in dirnames if d != ".git"]
            for f in filenames:
                p = Path(dirpath) / f
                try:
                    size = p.lstat().st_size
                except OSError:
                    continue
                plan.files += 1
                plan.size += size
                if report and plan.files % 500 == 0:
                    report(Progress(progress.COUNT, path, detail=str(plan.files)))
                if size > GITHUB_FILE_LIMIT:
                    plan.too_big.append(str(p.relative_to(folder)))
        return plan

    def publish(self, path: str, name: str, private: bool = True, description: str = "",
                report: progress.Reporter | None = None) -> Entry:
        """Create a GitHub repo and upload the folder to it: git init if
        needed, commit everything (respecting .gitignore) when there is no
        commit yet, push. The folder becomes a tree entry. Nothing on disk is
        removed; on failure the folder keeps whatever git state it reached."""
        def tell(step: str, **kw) -> None:
            if report:
                try:
                    report(Progress(step, path, **kw))
                except Exception:
                    pass
        tell(progress.COUNT)
        plan = self.publish_plan(path, report)
        path = plan.path
        if not valid_repo_name(name):
            raise OpError(f"{name!r} cannot be a GitHub repository name (letters, digits, . _ -)")
        if plan.too_big:
            raise OpError("GitHub refuses files over 100 MB: " + ", ".join(plan.too_big[:5]))
        if plan.nested:
            raise OpError("git repos inside would not be uploaded: " + ", ".join(plan.nested[:5]))
        if plan.files == 0 and not plan.has_commits:
            raise OpError(f"{path} is empty: there is nothing to upload")
        cred = self.auth.credential(auth.GITHUB)
        if cred is None:
            raise OpError("not logged in to GitHub")
        client = github.Client(cred.token)
        folder = self._abs(path)
        # Everything that can fail on this computer happens before the repo
        # exists on GitHub, so a refusal leaves no empty repo behind.
        try:
            if client.repo(f"{client.user().login}/{name}"):
                raise OpError(f"a repository named {name} already exists on your GitHub account")
            tell(progress.COMMIT, detail=str(plan.files))
            if not plan.has_git:
                gitops.run(["init", "-q", "-b", "main"], cwd=folder)
            if not plan.has_commits and not gitops.commit_all(folder, "Initial commit"):
                raise OpError(f"every file in {path} is ignored by .gitignore: nothing to upload")
            branch = gitops.run(["symbolic-ref", "--short", "HEAD"], cwd=folder).stdout.strip()
            tell(progress.CREATE)
            remote = client.create_repo(name, private, description)
            gitops.run(["remote", "add", "origin", remote.clone_url], cwd=folder)
        except github.LoginRejected as exc:
            raise OpError(f"the {cred.source} login for GitHub no longer works: log in again") from exc
        except github.GitHubError as exc:
            raise OpError(str(exc)) from exc
        except gitops.GitError as exc:
            raise OpError(f"preparing {path} for upload failed: {gitops.scrub(str(exc))}") from exc
        # The folder is linked now: record it before the upload, so a failed
        # push still leaves the tree describing what is on disk.
        self.tree.folders = {f for f in self.tree.folders if not paths.is_within(f, path)}
        entry = Entry(path, remotes.redact(remote.clone_url))
        self.tree.entries[path] = entry
        self.save()
        tell(progress.PUSH)
        try:
            args = ["push", "-u", "origin", branch]
            env = self.auth.git_env(remote.clone_url)
            if report:
                gitops.run_reporting(
                    [*args[:1], "--progress", *args[1:]],
                    lambda phase, pct, detail: tell(progress.PUSH, phase=phase, percent=pct, detail=detail),
                    cwd=folder, timeout=gitops.NETWORK_TIMEOUT, env=env)
            else:
                gitops.run([*args[:1], "--quiet", *args[1:]], cwd=folder,
                           timeout=gitops.NETWORK_TIMEOUT, env=env)
        except gitops.GitError as exc:
            raise OpError(f"{remote.full_name} was created and linked, but the upload failed: "
                          f"{gitops.scrub(str(exc))}") from exc
        return entry

    def _record(self, results: list[Result]) -> None:
        for r in results:
            if r.outcome != engine.SKIPPED:
                self.state.last_sync[r.path] = {"at": _now(), "outcome": r.outcome,
                                                "message": r.message}
        self.state.save()
