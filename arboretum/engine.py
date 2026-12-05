"""Network-facing work on single repos: clone (Getir) and sync (D24, D25)."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from arboretum import gitops, progress
from arboretum.disk import DiskState, UnsafePath, probe, safe_path
from arboretum.levels import Level
from arboretum.syncrules import Action, next_action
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


def get(root: Path, entry: Entry, env: dict[str, str] | None = None,
        report: progress.Reporter | None = None) -> Result:
    """Clone a placeholder (Getir)."""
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
                     _git_reporter(report, entry.path, progress.CLONE))
    except gitops.GitError as exc:
        dest.mkdir(parents=True, exist_ok=True)   # keep the placeholder if git removed it
        return _failure(entry.path, "clone", exc, [])
    return Result(entry.path, OK, "fetched", ["clone"])


def _rejected(exc: gitops.GitError) -> bool:
    out = exc.output
    return "[rejected]" in out or "fetch first" in out or "non-fast-forward" in out


def sync_repo(root: Path, entry: Entry, level: Level, machine_name: str,
              env: dict[str, str] | None = None, report: progress.Reporter | None = None) -> Result:
    if level == Level.FREE:
        return Result(entry.path, SKIPPED, "free level")
    state = probe(root, entry)
    if state in (DiskState.MISSING, DiskState.PLACEHOLDER):
        return get(root, entry, env, report)
    if state != DiskState.FETCHED:
        return Result(entry.path, ATTENTION, state.value)
    repo = root / entry.path
    actions: list[str] = []
    try:
        if report:
            report(progress.Progress(progress.FETCH, entry.path))
        gitops.fetch(repo, env, _git_reporter(report, entry.path, progress.FETCH))
    except gitops.GitError as exc:
        return _failure(entry.path, "fetch", exc, actions)
    committed = False
    push_retried = False
    step = "status"
    for _ in range(MAX_STEPS):
        try:
            step = "status"
            st = gitops.status(repo)
            d = next_action(level, st, committed)
            if d.action == Action.DONE:
                return Result(entry.path, OK, d.reason, actions)
            if d.action == Action.REPORT:
                return Result(entry.path, ATTENTION, d.reason, actions, d.needs_user)
            step = d.action.value
            if d.action == Action.COMMIT:
                if gitops.commit_all(repo, f"Arboretum auto-commit ({machine_name})"):
                    actions.append("commit")
                committed = True
            elif d.action == Action.FAST_FORWARD:
                gitops.fast_forward(repo)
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
                    gitops.push(repo, st.branch, env, _git_reporter(report, entry.path, progress.PUSH))
                    actions.append("push")
                except gitops.GitError as exc:
                    if _rejected(exc) and not push_retried:
                        push_retried = True
                        gitops.fetch(repo, env)
                        continue
                    return _failure(entry.path, "push", exc, actions)
        except gitops.GitError as exc:
            return _failure(entry.path, step, exc, actions)
    return Result(entry.path, ERROR, "gave up after too many steps", actions)


def run_parallel(fn: Callable[[Entry], Result], entries: Iterable[Entry]) -> list[Result]:
    entries = list(entries)
    if len(entries) <= 1:
        return [fn(e) for e in entries]
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        return list(pool.map(fn, entries))
