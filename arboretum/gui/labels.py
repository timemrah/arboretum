"""User-facing words for core values. All translated here, in one place."""

from __future__ import annotations

from datetime import datetime

from arboretum import progress, quota
from arboretum.browse import Item, Kind
from arboretum.disk import DiskState
from arboretum.gui.i18n import _, ngettext
from arboretum.levels import Level
from arboretum.syncrules import NO_UPSTREAM, Mode, Overview, RepoStatus, Signals, unpublished

# The automatic setting shows the chasing arrows and Sync Now the up/down
# arrows: swapped at the maintainer's word (2026-12-10, D74).
SYNC_ICON = "arboretum-sync-now-symbolic"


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


# Sync Now's choices, in the order the maintainer named them (D71).
MODES = (Mode.PULL, Mode.PUSH, Mode.SYNC, Mode.COMMIT)


def mode_name(mode: Mode) -> str:
    """What one Sync Now run does; picked each time (D54, D71)."""
    return {Mode.PULL: _("Pull"), Mode.PUSH: _("Push"), Mode.SYNC: _("Sync"),
            Mode.COMMIT: _("Commit and Sync…")}[mode]


SYNC_NOW_ICON = "arboretum-sync-symbolic"
CHECK_ICON = "view-refresh-symbolic"


def mode_icon(mode: Mode) -> str:
    """Pull and Push are the halves of the Sync Now icon; the pencil is the
    sign uncommitted changes carry in the badges (D92)."""
    return {Mode.PULL: "arboretum-pull-symbolic", Mode.PUSH: "arboretum-push-symbolic",
            Mode.SYNC: SYNC_NOW_ICON, Mode.COMMIT: "document-edit-symbolic"}[mode]


def mode_help(mode: Mode) -> str:
    what = {
        Mode.PULL: _("New commits are pulled. Nothing is pushed or committed."),
        Mode.PUSH: _("Your commits are pushed. Nothing is pulled or committed; where the remote "
                     "has new commits, nothing is pushed and you are told."),
        Mode.SYNC: _("New commits are pulled and your commits are pushed. Changes you have not "
                     "committed stay as they are."),
        Mode.COMMIT: _("Your changes, new files included, are committed with this message, then "
                       "new commits are pulled and yours are pushed."),
    }[mode]
    return what + " " + _("Repos that are not downloaded are left alone. Nothing is ever "
                          "force-pushed; where work conflicts, nothing changes and you are told.")


REPO_ICON = "arboretum-repo-symbolic"


def icon(item: Item) -> str:
    """A repo shows the repo mark, a folder the folder icon (D59): the
    maintainer could not tell a downloaded repo from a plain folder."""
    if item.kind == Kind.FILE:
        return "text-x-generic-symbolic"
    if item.kind == Kind.LINK:
        return "emblem-symbolic-link-symbolic"
    if item.kind == Kind.REPO:
        if item.state in (DiskState.FETCHED, DiskState.PLACEHOLDER, DiskState.MISSING):
            return REPO_ICON
        return "dialog-warning-symbolic"
    if item.kind == Kind.LOOSE_REPO:
        return REPO_ICON
    return "folder-symbolic"


def repo_mark(downloaded: bool, st: RepoStatus | None) -> tuple[str, str]:
    """Colour and tooltip of a tree repo's mark, the same in the list, the
    address row and the terminal header (D61, the maintainer's colours):
    red not downloaded, yellow changes not committed, blue commits not
    pushed, green all committed and pushed. Changes win over unpushed
    commits: they need a commit first."""
    if not downloaded:
        return "absent", _("Not downloaded")
    if st is None:
        return "clean", _("Downloaded")
    if st.changed or st.untracked or st.conflicted:
        return "dirty", _("Changes not committed")
    if st.ahead:
        return "ahead", _("Commits not pushed")
    if unpublished(st):
        return "ahead", _("Branch not on GitHub yet")
    return "clean", _("Everything committed and pushed")


def icon_style(item: Item) -> list[str]:
    """The mark's colour before the repo's status is read: red for a repo
    not downloaded, green for one on this computer (refined once git status
    is in, see repo_mark). Folders and git repos outside the tree stay
    plain, like every other icon."""
    if item.kind != Kind.REPO:
        return []
    if item.state == DiskState.FETCHED:
        return ["repo-mark", "clean"]
    if item.state in (DiskState.PLACEHOLDER, DiskState.MISSING):
        return ["repo-mark", "absent"]
    return []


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


def repo_detail(st: RepoStatus, counts: bool = True) -> str:
    """*counts*: False when the row shows them as signals (D60): the branch
    and anything wrong only."""
    bits = [st.branch or _("detached")]
    if st.in_progress:
        bits.append(_("{what} in progress").format(what=st.in_progress))
    if st.conflicted:
        bits.append(_("conflicts"))
    if unpublished(st):
        bits.append(_("not on GitHub yet"))
    elif not counts:
        pass
    else:
        if st.ahead:
            bits.append(ngettext("{n} commit to push", "{n} commits to push", st.ahead).format(n=st.ahead))
        if st.behind:
            bits.append(ngettext("{n} commit to pull", "{n} commits to pull", st.behind).format(n=st.behind))
    if st.changed and counts:
        bits.append(ngettext("{n} change", "{n} changes", st.changed).format(n=st.changed))
    if st.untracked and counts:
        bits.append(ngettext("{n} new file", "{n} new files", st.untracked).format(n=st.untracked))
    if len(bits) == 1 and st.upstream and not (st.ahead or st.behind or st.changed or st.untracked):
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


# ---- what a repo has waiting (D60, D61) ------------------------------------

def info_badges(item: Item) -> list[tuple[str, str, str]]:
    """(css class, text, tooltip) of a row before its git status is read:
    what used to be its subtitle, as a badge (D61)."""
    if item.kind == Kind.REPO and item.state == DiskState.FETCHED:
        return []       # the status badges come once git status is read
    if item.kind in (Kind.REPO, Kind.LOOSE_REPO, Kind.PROJECT):
        text = subtitle(item)
        return [("neutral", text, "")] if text else []
    return []


def status_badges(st: RepoStatus) -> list[tuple[str, str, str]]:
    """(css class, text, tooltip) of a downloaded repo: its branch, anything
    wrong, then what waits; "Up to date" when nothing does."""
    out = [("neutral", st.branch or _("detached"), _("Branch"))]
    if st.in_progress:
        out.append(("problem", _("{what} in progress").format(what=st.in_progress), ""))
    if st.conflicted:
        out.append(("problem", _("conflicts"), ""))
    if unpublished(st):
        # Blue like commits not pushed: every new branch starts here (D94).
        out.append(("outgoing", _("not on GitHub yet"),
                    _("This branch is only on this computer. It can be synced once it is pushed "
                      "to GitHub.")))
    if st.behind:
        out.append(("incoming", _("Remote +{n}").format(n=st.behind),
                    ngettext("The remote has {n} commit this computer does not have yet",
                             "The remote has {n} commits this computer does not have yet",
                             st.behind).format(n=st.behind)))
    if st.ahead:
        out.append(("outgoing", ngettext("↑ {n} not pushed", "↑ {n} not pushed",
                                         st.ahead).format(n=st.ahead), ""))
    changed = st.changed + st.untracked + st.conflicted
    if changed:
        out.append(("changed", ngettext("✎ {n} change", "✎ {n} changes", changed).format(n=changed), ""))
    if len(out) == 1 and st.upstream:
        out.append(("ok", _("up to date"), ""))
    return out


def folder_signal_texts(waiting: dict[str, list[str]]) -> list[tuple[str, str, str]]:
    """(css class, text, tooltip) per kind, for a folder's row: how many
    repos below it have something waiting, and which."""
    words = {
        "incoming": (lambda n: ngettext("Remote: {n} repo", "Remote: {n} repos", n),
                     _("New commits on the remote")),
        "outgoing": (lambda n: ngettext("↑ {n} repo", "↑ {n} repos", n),
                     _("Commits not pushed")),
        "changed": (lambda n: ngettext("✎ {n} repo", "✎ {n} repos", n),
                    _("Changes not committed")),
    }
    out = []
    for kind, (text, what) in words.items():
        paths = waiting.get(kind) or []
        if paths:
            out.append((kind, text(len(paths)).format(n=len(paths)), what + ":\n" + "\n".join(paths)))
    return out


def action_summary(sig: Signals) -> str:
    """Keep combined counts compact beside the action. The tooltip spells them out."""
    parts = []
    if sig.changed:
        parts.append(ngettext("{n} change", "{n} changes", sig.changed).format(n=sig.changed))
    elif not (sig.incoming and sig.outgoing):
        return banner_text(sig)
    if sig.outgoing:
        parts.append(f"↑{sig.outgoing}")
    if sig.incoming:
        parts.append(f"↓{sig.incoming}")
    return "  ".join(parts)


def banner_text(sig: Signals) -> str:
    """Inside a repo: everything it has waiting, in one sentence."""
    parts = []
    if sig.incoming:
        parts.append(ngettext("{n} new commit on the remote", "{n} new commits on the remote",
                              sig.incoming).format(n=sig.incoming))
    if sig.outgoing:
        parts.append(ngettext("{n} commit not pushed", "{n} commits not pushed",
                              sig.outgoing).format(n=sig.outgoing))
    if sig.changed:
        parts.append(ngettext("{n} change not committed", "{n} changes not committed",
                              sig.changed).format(n=sig.changed))
    return " · ".join(parts)


def result_text(message: str) -> str:
    """A sync result's message as the user reads it."""
    if message == NO_UPSTREAM:
        return _("this branch is not on GitHub yet, so it was not synced")
    return message


def overview_mark(ov: Overview) -> tuple[str, list[str], str]:
    """Icon, its style and a tooltip for every downloaded repo at once (D65),
    in the colours of a single repo's mark (D61): a problem first, then
    changes (yellow), commits not pushed (blue), else green. Commits waiting
    on the remote leave it green, as on a repo row; their badge says it."""
    if ov.problems:
        return "dialog-warning-symbolic", ["repo-mark", "problem"], _("A repo needs a look")
    if ov.changed:
        return REPO_ICON, ["repo-mark", "dirty"], _("Changes not committed")
    if ov.outgoing:
        return REPO_ICON, ["repo-mark", "ahead"], _("Commits not pushed")
    if ov.unpublished:
        return REPO_ICON, ["repo-mark", "ahead"], _("Branch not on GitHub yet")
    return REPO_ICON, ["repo-mark", "clean"], _("Everything committed and pushed")


def overview_badges(ov: Overview) -> list[tuple[str, str, str]]:
    """(css class, text, tooltip) for the header: "All in sync", or how
    many repos have each kind of thing waiting."""
    if ov.in_sync:
        return [("ok", _("All in sync"), "")]
    out = []
    if ov.problems:
        out.append(("problem", ngettext("⚠ {n} repo", "⚠ {n} repos", len(ov.problems))
                    .format(n=len(ov.problems)), _("Needs a look") + ":\n" + "\n".join(ov.problems)))
    out += folder_signal_texts({"incoming": ov.incoming, "outgoing": ov.outgoing,
                                "changed": ov.changed})
    if ov.unpublished:
        n = len(ov.unpublished)
        out.append(("outgoing", ngettext("New branch: {n} repo", "New branch: {n} repos", n).format(n=n),
                    _("Branch not on GitHub yet") + ":\n" + "\n".join(ov.unpublished)))
    return out


def overview_heading(ov: Overview) -> str:
    if ov.in_sync:
        return ngettext("{n} downloaded repo, in sync", "All {n} downloaded repos in sync",
                        ov.total).format(n=ov.total)
    return ngettext("{w} of {n} downloaded repo waits", "{w} of {n} downloaded repos wait",
                    ov.total).format(w=len(ov.waiting), n=ov.total)


def overview_groups(ov: Overview) -> list[tuple[str, str, list[str]]]:
    """(css class, title, repos) of what waits, most pressing first; empty
    groups left out."""
    groups = [("problem", _("Needs a look"), ov.problems),
              ("changed", _("Changes not committed"), ov.changed),
              ("outgoing", _("Commits not pushed"), ov.outgoing),
              ("outgoing", _("Branch not on GitHub yet"), ov.unpublished),
              ("incoming", _("New commits on the remote"), ov.incoming)]
    return [g for g in groups if g[2]]


def overview_rows(ov: Overview, statuses: dict[str, RepoStatus]):
    """One row per path in order of urgency, including failed syncs with clean Git status."""
    paths = dict.fromkeys(path for _, _, group in overview_groups(ov) for path in group)
    problems = set(ov.problems)
    for path in paths:
        badges = [b for b in status_badges(statuses[path]) if b[0] not in ("neutral", "ok")]
        if path in problems and not any(b[0] == "problem" for b in badges):
            badges.insert(0, ("problem", _("Needs a look"), ""))
        yield path, badges


def checked_text(last_check: str | None, now: datetime | None = None) -> str:
    """When the remotes were last looked at: what "on the remote" is worth."""
    if not last_check:
        return _("Remotes not checked yet")
    try:
        when = datetime.fromisoformat(last_check).astimezone()
    except ValueError:
        return _("Remotes not checked yet")
    now = (now or datetime.now()).astimezone()
    if when.date() == now.date():
        return _("Remotes checked at {time}").format(time=when.strftime("%H:%M"))
    return _("Remotes checked on {date}").format(date=when.strftime("%d.%m.%Y %H:%M"))


# --- plan limits of the coding agents (D113) ---------------------------------

def quota_window(window: str) -> str:
    return {quota.SESSION: _("5 hours"), quota.WEEK: _("Week"), quota.MONTH: _("Month")}[window]


def quota_level(used: int) -> str:
    """CSS class: plenty, low or out."""
    return "out" if used >= 90 else "low" if used >= 75 else "plenty"


def quota_reset(at: float | None, now: datetime) -> str:
    """When the window starts over: the time today, else with the date."""
    if at is None:
        return ""
    when = datetime.fromtimestamp(at)
    return when.strftime("%H:%M" if when.date() == now.date() else "%d.%m %H:%M")


def quota_tip(meter: quota.Meter, now: datetime) -> str:
    text = _("{window}: {n}% used").format(window=quota_window(meter.window), n=meter.percent)
    reset = quota_reset(meter.resets_at, now)
    return text + " · " + _("resets {time}").format(time=reset) if reset else text
