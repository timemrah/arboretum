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


def next_action(level: Level, st: RepoStatus, committed: bool = False) -> Decision:
    """*committed* is True once this run already made its auto-commit, so a
    hook that leaves files behind cannot cause a commit loop."""
    if level == Level.FREE:
        return Decision(Action.DONE, "free level")
    if st.in_progress:
        return Decision(Action.REPORT, f"{st.in_progress} in progress", needs_user=True)
    if st.conflicted:
        return Decision(Action.REPORT, "unresolved conflicts", needs_user=True)
    if st.detached:
        return Decision(Action.REPORT, "detached HEAD")
    if level == Level.AUTOCOMMIT and (st.changed or st.untracked) and not committed:
        return Decision(Action.COMMIT)
    if st.changed:
        return Decision(Action.REPORT, "uncommitted changes")
    if st.upstream is None:
        return Decision(Action.REPORT, "branch has no upstream")
    if st.behind and not st.ahead:
        return Decision(Action.FAST_FORWARD)
    # Every level above FREE pushes (D44 retired the pull-only level).
    if st.ahead and not st.behind:
        return Decision(Action.PUSH)
    if st.ahead and st.behind:
        return Decision(Action.REBASE)
    return Decision(Action.DONE, "up to date")
