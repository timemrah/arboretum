"""User-facing words for core values. All translated here, in one place."""

from __future__ import annotations

from arboretum.browse import Item, Kind
from arboretum.disk import DiskState
from arboretum.gui.i18n import _, ngettext
from arboretum.levels import AUTO, MANUAL, Level
from arboretum.syncrules import RepoStatus


def level_name(level: Level) -> str:
    return {Level.PLACE: _("Placeholder only"), Level.FETCH: _("Download and keep current"),
            Level.SYNC: _("Sync"), Level.AUTOCOMMIT: _("Sync + automatic commit")}[level]


def level_help(level: Level) -> str:
    return {
        Level.PLACE: _("Only an empty folder marks the place. Download it with Get when you need it."),
        Level.FETCH: _("Downloads the repo and pulls new commits when there are no local edits. "
                       "Never pushes."),
        Level.SYNC: _("Also pushes your commits. Diverged work is rebased; on a conflict nothing "
                      "changes and you are told."),
        Level.AUTOCOMMIT: _("Also commits uncommitted changes automatically before syncing."),
    }[level]


def trigger_name(trigger: str) -> str:
    return {AUTO: _("Automatic"), MANUAL: _("Manual")}.get(trigger, trigger)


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
