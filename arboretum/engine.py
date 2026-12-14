"""Network-facing work on single repos: clone (Getir) and sync (D24, D25)."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from arboretum import gitops, progress, trash
from arboretum.disk import DiskState, UnsafePath, probe, safe_path
from arboretum.syncrules import NO_UPSTREAM, Action, Mode, RepoStatus, next_action
from arboretum.tree import Entry

OK, ATTENTION, SKIPPED, ERROR = "ok", "attention", "skipped", "error"
WORKERS = 4
MAX_STEPS = 8


@dataclass
class Result:
    path: str
    outcome: str
    message: str = ""
    actions: list[str] = field(default_factory=list)
    needs_user: bool = False    # deserves a notification (D33)


def needs_look(outcome: str | None, message: str | None) -> bool:
    """Whether a run's result is worth a warning. A branch not pushed yet is
    not: its badge already says it, calmly (D94)."""
    return outcome in (ATTENTION, ERROR) and message != NO_UPSTREAM


GONE = "repository not on GitHub: deleted, or this login cannot see it"


def unreachable(message: str | None) -> bool:
    """The run did not get through to the remote; only reaching it again
    shows that this is over, nothing on this computer does."""
    return (message or "").startswith("fetch") or message == GONE


def still_failed(outcome: str | None, message: str | None, st: RepoStatus) -> bool:
    """Whether the last run's trouble is still there, given the repo as it is
    now. The user often settles it outside the app (a terminal, an agent),
    and a warning about something already fixed is a wrong one (D95)."""
    if not needs_look(outcome, message):
        return False
    if unreachable(message):
        return True
    if (message or "").startswith("push"):
        return bool(st.ahead)
    if (message or "").startswith("commit"):
        return st.has_local_edits
    # The rest came from the repo's own state: over once a plain sync has
    # nothing left to bring in or replay.
    return next_action(Mode.SYNC, st).action not in (Action.DONE, Action.PUSH)


def _git_reporter(report: progress.Reporter | None, path: str, step: str):
    """A gitops on_progress that forwards to *report*, or None without one."""
    if report is None:
        return None
    return lambda phase, pct, detail: report(
        progress.Progress(step, path, phase=phase, percent=pct, detail=detail))


def _failure(path: str, step: str, exc: gitops.GitError, actions: list[str]) -> Result:
    if exc.auth_failure:
        return Result(path, ATTENTION, f"{step}: login to the remote failed", actions, True)
    lines = [ln for ln in exc.output.splitlines() if ln.strip()]
    detail = lines[-1] if lines else str(exc)
    return Result(path, ERROR, f"{step} failed: {detail}", actions, step == "push")


STOPPED = "stopped"      # message of a SKIPPED result the user stopped (D56)


def get(root: Path, entry: Entry, env: dict[str, str] | None = None,
        report: progress.Reporter | None = None, cancel: progress.Cancel | None = None) -> Result:
    """Clone a placeholder (Getir)."""
    if cancel and cancel.cancelled:
        return Result(entry.path, SKIPPED, STOPPED)
    state = probe(root, entry)
    if state == DiskState.FETCHED:
        return Result(entry.path, SKIPPED, "already fetched")
    if state not in (DiskState.MISSING, DiskState.PLACEHOLDER):
        return Result(entry.path, ATTENTION, f"cannot fetch: {state.value}")
    try:
        dest = safe_path(root, entry.path)
    except UnsafePath as exc:
        return Result(entry.path, ATTENTION, str(exc))
    dest.mkdir(parents=True, exist_ok=True)
    try:
        if report:
            report(progress.Progress(progress.CLONE, entry.path))
        gitops.clone(entry.remote, dest, entry.branch, env,
                     _git_reporter(report, entry.path, progress.CLONE), cancel)
    except gitops.Cancelled:
        # git removed what it had written; the placeholder stays as it was.
        _clear_half_clone(dest)
        return Result(entry.path, SKIPPED, STOPPED)
    except gitops.GitError as exc:
        _clear_half_clone(dest)
        return _failure(entry.path, "clone", exc, [])
    return Result(entry.path, OK, "fetched", ["clone"])


# Replaced in tests; the real one moves to the desktop trash or Recycle Bin.
discard = trash.trash


def _clear_half_clone(dest: Path) -> None:
    """Leave the placeholder as it was before a clone that did not finish.
    git removes a half clone itself when it is asked to stop, but a process
    ended hard (Windows has no SIGTERM, D88; a timeout everywhere) leaves it
    behind and the folder would stay "not empty" for ever. The folder was an
    empty placeholder when the clone began, so all it holds is git's: it goes
    to the trash, never deleted (product rule), and an empty folder returns."""
    try:
        if dest.is_dir() and any(dest.iterdir()):
            discard(dest)
    except (OSError, trash.TrashError):
        pass                # left as it is: shown as "not empty", the user decides
    dest.mkdir(parents=True, exist_ok=True)


def _rejected(exc: gitops.GitError) -> bool:
    out = exc.output
    return "[rejected]" in out or "fetch first" in out or "non-fast-forward" in out


def _would_overwrite(exc: gitops.GitError) -> bool:
    out = exc.output
    return "would be overwritten" in out or "untracked working tree files" in out


def sync_repo(root: Path, entry: Entry, mode: Mode, machine_name: str,
              env: dict[str, str] | None = None, report: progress.Reporter | None = None,
              message: str | None = None, cancel: progress.Cancel | None = None) -> Result:
    """One sync run of a downloaded repo in *mode* (D54). A repo that is not
    downloaded is never cloned here: downloading is Getir's job (D48, D54).
    *message*: the commit message of Mode.COMMIT; the timer's own by default."""
    if cancel and cancel.cancelled:
        return Result(entry.path, SKIPPED, STOPPED)
    state = probe(root, entry)
    if state in (DiskState.MISSING, DiskState.PLACEHOLDER):
        return Result(entry.path, SKIPPED, "not downloaded")
    if state != DiskState.FETCHED:
        return Result(entry.path, ATTENTION, state.value)
    repo = root / entry.path
    actions: list[str] = []
    try:
        if report:
            report(progress.Progress(progress.FETCH, entry.path))
        gitops.fetch(repo, env, _git_reporter(report, entry.path, progress.FETCH), cancel)
    except gitops.Cancelled:
        return Result(entry.path, SKIPPED, STOPPED)
    except gitops.GitError as exc:
        return _failure(entry.path, "fetch", exc, actions)
    committed = False
    push_retried = False
    step = "status"
    for _ in range(MAX_STEPS):
        if cancel and cancel.cancelled:
            # Between steps: whatever ran is complete, the repo is consistent.
            return Result(entry.path, SKIPPED, STOPPED, actions)
        try:
            step = "status"
            st = gitops.status(repo)
            d = next_action(mode, st, committed)
            if d.action == Action.DONE:
                return Result(entry.path, OK, d.reason, actions)
            if d.action == Action.REPORT:
                return Result(entry.path, ATTENTION, d.reason, actions, d.needs_user)
            step = d.action.value
            if d.action == Action.COMMIT:
                if gitops.commit_all(repo, message or f"Arboretum auto-commit ({machine_name})"):
                    actions.append("commit")
                committed = True
            elif d.action == Action.FAST_FORWARD:
                try:
                    gitops.fast_forward(repo)
                except gitops.GitError as exc:
                    if not _would_overwrite(exc):
                        raise
                    # git refused before touching anything: the user's edits stay.
                    return Result(entry.path, ATTENTION,
                                  "new commits change files you are editing; nothing changed",
                                  actions, True)
                actions.append("fast-forward")
            elif d.action == Action.REBASE:
                if not gitops.rebase_onto_upstream(repo):
                    return Result(entry.path, ATTENTION,
                                  "conflicts with remote changes; rebase aborted, nothing changed",
                                  actions, True)
                actions.append("rebase")
            elif d.action == Action.PUSH:
                try:
                    if report:
                        report(progress.Progress(progress.PUSH, entry.path))
                    gitops.push(repo, st.branch, env, _git_reporter(report, entry.path, progress.PUSH),
                                cancel)
                    actions.append("push")
                except gitops.Cancelled:
                    return Result(entry.path, SKIPPED, STOPPED, actions)
                except gitops.GitError as exc:
                    if _rejected(exc) and not push_retried:
                        push_retried = True
                        gitops.fetch(repo, env, cancel=cancel)
                        continue
                    return _failure(entry.path, "push", exc, actions)
        except gitops.Cancelled:
            return Result(entry.path, SKIPPED, STOPPED, actions)
        except gitops.GitError as exc:
            return _failure(entry.path, step, exc, actions)
    return Result(entry.path, ERROR, "gave up after too many steps", actions)


def check_repo(root: Path, entry: Entry, env: dict[str, str] | None = None,
               report: progress.Reporter | None = None, cancel: progress.Cancel | None = None) -> Result:
    """Look at the remote (D60): `git fetch` only, which moves the
    remote-tracking refs and nothing else. The working tree, the branches
    and the user's commits stay exactly as they are; afterwards `git status`
    tells how far behind or ahead the repo is."""
    if cancel and cancel.cancelled:
        return Result(entry.path, SKIPPED, STOPPED)
    if probe(root, entry) != DiskState.FETCHED:
        return Result(entry.path, SKIPPED, "not downloaded")
    try:
        if report:
            report(progress.Progress(progress.FETCH, entry.path))
        gitops.fetch(root / entry.path, env, _git_reporter(report, entry.path, progress.FETCH), cancel)
    except gitops.Cancelled:
        return Result(entry.path, SKIPPED, STOPPED)
    except gitops.GitError as exc:
        return _failure(entry.path, "fetch", exc, [])
    return Result(entry.path, OK, "checked")


def run_parallel(fn: Callable[[Entry], Result], entries: Iterable[Entry]) -> list[Result]:
    entries = list(entries)
    if len(entries) <= 1:
        return [fn(e) for e in entries]
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        return list(pool.map(fn, entries))
