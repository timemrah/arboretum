"""User-facing words for core values. All translated here, in one place."""

from __future__ import annotations

from arboretum import progress
from arboretum.browse import Item, Kind
from arboretum.disk import DiskState
from arboretum.gui.i18n import _, ngettext
from arboretum.levels import Level
from arboretum.syncrules import Mode, RepoStatus

SYNC_ICON = "arboretum-sync-symbolic"


def level_name(level: Level) -> str:
    """The automatic sync setting (D54), shown after SYNC_ICON (D58): only
    what runs by itself."""
    return {Level.FREE: _("Off"), Level.SYNC: _("On"), Level.AUTOCOMMIT: _("On (commit)")}[level]


def level_help(level: Level) -> str:
    return {
        Level.FREE: _("Nothing runs by itself here. Sync Now and Get work whenever you click them."),
        Level.SYNC: _("Pulls new commits and pushes the ones you made, by itself. Changes you have "
                      "not committed stay as they are. Repos that are not downloaded are left alone."),
        Level.AUTOCOMMIT: _("Like On, and first commits your changes, new files included, "
                            "by itself."),
    }[level]


def mode_name(mode: Mode) -> str:
    """What one Sync Now run does; picked each time (D54)."""
    return {Mode.PULL: _("Pull Only"), Mode.SYNC: _("Sync (Pull and Push)"),
            Mode.COMMIT: _("Commit and Sync…")}[mode]


def mode_help(mode: Mode) -> str:
    what = {
        Mode.PULL: _("New commits are pulled. Nothing is pushed or committed."),
        Mode.SYNC: _("New commits are pulled and your commits are pushed. Changes you have not "
                     "committed stay as they are."),
        Mode.COMMIT: _("Your changes, new files included, are committed with this message, then "
                       "new commits are pulled and yours are pushed."),
    }[mode]
    return what + " " + _("Repos that are not downloaded are left alone. Nothing is ever "
                          "force-pushed; where work conflicts, nothing changes and you are told.")


def icon(item: Item) -> str:
    if item.kind == Kind.FILE:
        return "text-x-generic-symbolic"
    if item.kind == Kind.LINK:
        return "emblem-symbolic-link-symbolic"
    if item.kind == Kind.REPO:
        if item.state in (DiskState.PLACEHOLDER, DiskState.MISSING):
            return "folder-remote-symbolic"
        if item.state != DiskState.FETCHED:
            return "dialog-warning-symbolic"
    return "folder-symbolic"


def subtitle(item: Item) -> str:
    if item.kind == Kind.FOLDER:
        if item.state == DiskState.MISSING:
            return _("Folder missing; it is created again on the next refresh")
        if not item.repos:
            return _("No repos yet")
        return ngettext("{n} repo", "{n} repos", item.repos).format(n=item.repos)
    if item.kind == Kind.REPO:
        return {
            DiskState.PLACEHOLDER: _("Not downloaded"),
            DiskState.MISSING: _("Folder missing"),
            DiskState.FETCHED: _("Downloaded"),
            DiskState.WRONG_ORIGIN: _("Holds a different repository; left alone"),
            DiskState.NOT_EMPTY: _("Holds other files; cannot download here"),
            DiskState.NOT_A_DIR: _("A file is in the way"),
            DiskState.UNSAFE: _("The path goes through a link; left alone"),
        }.get(item.state, "")
    if item.kind == Kind.LOOSE_REPO:
        return _("Git repo, no longer in the tree") if item.orphan else _("Git repo, not in the tree")
    if item.kind == Kind.PROJECT:
        return _("Not in git; stays on this computer")
    if item.kind == Kind.LINK:
        return _("Link")
    return ""


def repo_detail(st: RepoStatus) -> str:
    bits = [st.branch or _("detached")]
    if st.in_progress:
        bits.append(_("{what} in progress").format(what=st.in_progress))
    if st.conflicted:
        bits.append(_("conflicts"))
    if st.upstream is None:
        bits.append(_("no upstream"))
    else:
        if st.ahead:
            bits.append(ngettext("{n} commit to push", "{n} commits to push", st.ahead).format(n=st.ahead))
        if st.behind:
            bits.append(ngettext("{n} commit to pull", "{n} commits to pull", st.behind).format(n=st.behind))
    if st.changed:
        bits.append(ngettext("{n} change", "{n} changes", st.changed).format(n=st.changed))
    if st.untracked:
        bits.append(ngettext("{n} new file", "{n} new files", st.untracked).format(n=st.untracked))
    if len(bits) == 1 and st.upstream:
        bits.append(_("up to date"))
    return " · ".join(bits)


# ---- progress of a running task (D47) ------------------------------------

def _step_text(step: str) -> str:
    return {
        progress.CLONE: _("downloading"),
        progress.FETCH: _("checking for new commits"),
        progress.PUSH: _("uploading"),
        progress.COUNT: _("counting files"),
        progress.COMMIT: _("preparing the first commit"),
        progress.CREATE: _("creating the repository on GitHub"),
    }.get(step, "")


def _phase_text(phase: str) -> str:
    return {
        "Receiving objects": _("receiving"),
        "Resolving deltas": _("unpacking"),
        "Writing objects": _("sending"),
        "Compressing objects": _("compressing"),
        "Counting objects": _("counting"),
        "Enumerating objects": _("counting"),
        "Updating files": _("writing files"),
        "remote": _("the server is preparing"),
    }.get(phase, phase)


def _same(a: str, b: str) -> bool:
    fold = lambda s: s.lower().replace("\u0307", "").rstrip("…")  # noqa: E731  (Turkish İ)
    return fold(a) == fold(b)


def progress_text(p: progress.Progress, title: str = "") -> tuple[str, float | None]:
    """The bar's detail line and how full it is (None: unknown, the bar pulses).
    A step that only repeats the task's *title* is left out."""
    if p.total > 1:
        head = _("{done} of {total} finished").format(done=p.done, total=p.total)
        tail = p.path if p.step != progress.FINISHED else ""
        return " · ".join(x for x in (head, tail) if x), p.done / p.total
    step = _step_text(p.step)
    parts = [p.path, "" if _same(step, title) else step]
    if p.phase:
        parts.append(_phase_text(p.phase))
    if p.step in (progress.COUNT, progress.COMMIT) and p.detail.isdigit():
        n = int(p.detail)
        parts.append(ngettext("{n} file", "{n} files", n).format(n=n))
    elif p.detail:
        parts.append(p.detail.replace("/s", _("/s")))
    fraction = None if p.percent is None else p.percent / 100
    return " · ".join(x for x in parts if x), fraction
