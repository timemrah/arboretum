"""What to do next for one repo, given its level and current status (D25).

Pure. The engine calls next_action, performs it, re-reads the status and asks
again, until the answer is Done or Report.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from arboretum.levels import Level


@dataclass(frozen=True)
class RepoStatus:
    branch: str | None          # None when detached
    upstream: str | None
    ahead: int = 0
    behind: int = 0
    changed: int = 0            # tracked files with changes (staged or not)
    untracked: int = 0
    conflicted: int = 0
    in_progress: str | None = None   # "rebase", "merge", "cherry-pick", ...
    initial: bool = False       # no commits yet

    @property
    def detached(self) -> bool:
        return self.branch is None

    @property
    def has_local_edits(self) -> bool:
        return bool(self.changed or self.untracked or self.conflicted)


class Mode(Enum):
    """What one sync run does (D54). The user picks it for Sync Now; the
    timer takes it from the folder's automatic setting (mode_for)."""
    PULL = "pull"           # fetch and bring in remote commits; never push
    PUSH = "push"           # send local commits; never pull, rebase or commit (D71)
    SYNC = "sync"           # pull, then push local commits
    COMMIT = "commit"       # commit local changes first, then sync


def mode_for(level: Level) -> Mode | None:
    """The automatic run for a folder's level; None: nothing runs by itself."""
    return {Level.SYNC: Mode.SYNC, Level.AUTOCOMMIT: Mode.COMMIT}.get(level)


# The report for a branch that was never pushed. Compared with to tell this
# ordinary state from trouble (D94), also in state files written earlier.
NO_UPSTREAM = "branch has no upstream"


class Action(Enum):
    COMMIT = "commit"
    FAST_FORWARD = "fast-forward"
    PUSH = "push"
    REBASE = "rebase"
    DONE = "done"
    REPORT = "report"


@dataclass(frozen=True)
class Decision:
    action: Action
    reason: str = ""
    needs_user: bool = False    # worth a notification (D33)


def next_action(mode: Mode, st: RepoStatus, committed: bool = False) -> Decision:
    """*committed* is True once this run already made its commit, so a hook
    that leaves files behind cannot cause a commit loop.

    Uncommitted changes do not stop a pull or a push (D54): a fast-forward
    that would touch a changed file is refused by git itself and nothing is
    lost, and a push never touches the working tree. Only replaying local
    commits (rebase) needs a clean tree, and stashing is never done."""
    if st.in_progress:
        return Decision(Action.REPORT, f"{st.in_progress} in progress", needs_user=True)
    if st.conflicted:
        return Decision(Action.REPORT, "unresolved conflicts", needs_user=True)
    if st.detached:
        return Decision(Action.REPORT, "detached HEAD")
    if mode == Mode.COMMIT and (st.changed or st.untracked) and not committed:
        return Decision(Action.COMMIT)
    if st.upstream is None:
        return Decision(Action.REPORT, NO_UPSTREAM)
    if mode == Mode.PUSH:
        # Only what is already committed goes out; the remote's commits are
        # never brought in, so history that diverged waits for a sync (D71).
        if st.ahead and st.behind:
            return Decision(Action.REPORT, "the remote has new commits; sync to pull them first")
        if st.ahead:
            return Decision(Action.PUSH)
        if st.behind:
            return Decision(Action.DONE, f"{st.behind} new commits on the remote, not pulled")
        return Decision(Action.DONE, "up to date")
    if st.behind and not st.ahead:
        return Decision(Action.FAST_FORWARD)
    if st.ahead and not st.behind:
        if mode == Mode.PULL:
            return Decision(Action.DONE, f"{st.ahead} commits not pushed")
        return Decision(Action.PUSH)
    if st.ahead and st.behind:
        if st.changed:
            return Decision(Action.REPORT, "uncommitted changes; local and remote commits diverged",
                            needs_user=True)
        return Decision(Action.REBASE)
    return Decision(Action.DONE, "up to date")


@dataclass(frozen=True)
class Signals:
    """What a repo has waiting, in the user's terms (D60)."""
    incoming: int = 0       # commits on the remote not here yet
    outgoing: int = 0       # commits here not on the remote yet
    changed: int = 0        # files changed or new, not committed

    @property
    def any(self) -> bool:
        return bool(self.incoming or self.outgoing or self.changed)


def signals(st: RepoStatus) -> Signals:
    return Signals(st.behind, st.ahead, st.changed + st.untracked + st.conflicted)


def tally(statuses: dict[str, RepoStatus], base: str) -> dict[str, list[str]]:
    """Repos at or below *base* ("" = all) with something waiting, by kind:
    {"incoming": [...], "outgoing": [...], "changed": [...]}, paths sorted.
    A folder shows these counts so a waiting repo is seen from above (D60)."""
    out: dict[str, list[str]] = {"incoming": [], "outgoing": [], "changed": []}
    for path in sorted(statuses):
        if base and not (path == base or path.startswith(base + "/")):
            continue
        sig = signals(statuses[path])
        if sig.incoming:
            out["incoming"].append(path)
        if sig.outgoing:
            out["outgoing"].append(path)
        if sig.changed:
            out["changed"].append(path)
    return out


def problem(st: RepoStatus) -> bool:
    """A repo a plain sync cannot settle: the user has to look at it."""
    return bool(st.in_progress or st.conflicted)


def unpublished(st: RepoStatus) -> bool:
    """On a branch that is only on this computer. How every new branch
    starts, so something that waits, not a problem (D94)."""
    return st.upstream is None and st.branch is not None


@dataclass(frozen=True)
class Overview:
    """Every downloaded repo of the tree at a glance, wherever the user is
    (D65): how many there are and which have something waiting."""
    total: int
    incoming: list[str]
    outgoing: list[str]
    changed: list[str]
    problems: list[str]
    unpublished: list[str]      # on a branch the remote does not have (D94)

    @property
    def waiting(self) -> list[str]:
        return sorted({*self.incoming, *self.outgoing, *self.changed, *self.problems, *self.unpublished})

    @property
    def in_sync(self) -> bool:
        return not self.waiting


def overview(statuses: dict[str, RepoStatus], failed: set[str] | frozenset[str] = frozenset()) -> Overview:
    """*failed*: repos whose last get/sync needs attention; counted as
    problems only while they are downloaded (in *statuses*)."""
    waiting = tally(statuses, "")
    problems = sorted(p for p, st in statuses.items() if problem(st) or p in failed)
    return Overview(len(statuses), waiting["incoming"], waiting["outgoing"], waiting["changed"], problems,
                    sorted(p for p, st in statuses.items() if unpublished(st)))


def due(now: float, last_check: float | None, last_sync: float | None,
        check_minutes: int, sync_minutes: int) -> tuple[bool, bool]:
    """Whether the remote check and the automatic sync are due (D63): each
    on its own schedule, both at once when the app starts (None = never
    ran). Times in seconds, monotonic."""
    check = last_check is None or now - last_check >= check_minutes * 60
    sync = last_sync is None or now - last_sync >= sync_minutes * 60
    return check, sync
