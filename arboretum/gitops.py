"""Thin wrapper over the git CLI (D9).

Every call runs non-interactively: git must never wait for a password on a
terminal nobody is looking at. Output is parsed in the C locale.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path

from arboretum import progress
from arboretum.syncrules import RepoStatus

# (phase, percent, detail) of a transfer, parsed from git's --progress output
OnProgress = Callable[[str, int, str], None]

CLONE_TIMEOUT = 3600
NETWORK_TIMEOUT = 300
LOCAL_TIMEOUT = 60

_CREDENTIALS_IN_URL = re.compile(r"(\w+://)[^/@\s]+@")
_AUTH_FAILURE = re.compile(
    r"Authentication failed|could not read Username|could not read Password|"
    r"Permission denied \(publickey|terminal prompts disabled|"
    r"Invalid username or password|HTTP Basic: Access denied",
    re.IGNORECASE,
)


class GitError(RuntimeError):
    def __init__(self, args: list[str], returncode: int | None, output: str):
        self.args_ = args
        self.returncode = returncode
        self.output = scrub(output.strip())
        super().__init__(f"git {' '.join(args[:2])} failed ({returncode}): {self.output[-500:]}")

    @property
    def auth_failure(self) -> bool:
        return bool(_AUTH_FAILURE.search(self.output))


class Cancelled(GitError):
    """The user stopped the run (D56); the git process was ended."""

    def __init__(self, args: list[str]):
        super().__init__(args, None, "stopped")


def scrub(text: str) -> str:
    """Remove credentials embedded in URLs from text meant for logs or the UI."""
    return _CREDENTIALS_IN_URL.sub(r"\1", text)


def _env(extra: dict[str, str] | None) -> dict[str, str]:
    env = dict(os.environ)
    for var in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY"):
        env.pop(var, None)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["LC_ALL"] = "C"
    env["LANGUAGE"] = "C"
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    if extra:
        env.update(extra)
    return env


def run(args: list[str], cwd: Path | None = None, timeout: int = LOCAL_TIMEOUT,
        check: bool = True, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    try:
        proc = subprocess.run(
            ["git", *args], cwd=cwd, env=_env(env), stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise GitError(args, None, f"timed out after {timeout}s") from exc
    if check and proc.returncode != 0:
        raise GitError(args, proc.returncode, proc.stderr + proc.stdout)
    return proc


def run_reporting(args: list[str], on_progress: OnProgress | None, cwd: Path | None = None,
                  timeout: int = LOCAL_TIMEOUT, env: dict[str, str] | None = None,
                  cancel: progress.Cancel | None = None) -> subprocess.CompletedProcess:
    """Like run(check=True) for a command given --progress: progress lines go
    to *on_progress* as they come and are left out of the error output.
    *cancel* ends the process group (git cleans up a half clone itself)."""
    try:
        # Own process group: a timeout also ends the helpers git started
        # (ssh, remote helpers), which would otherwise keep the pipes open.
        proc = subprocess.Popen(["git", *args], cwd=cwd, env=_env(env), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    except OSError as exc:
        raise GitError(args, None, str(exc)) from exc
    kept: list[str] = []
    out: list[bytes] = []

    def stop() -> None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    hook = cancel.add(stop) if cancel else None

    def line(raw: bytes) -> None:
        text = raw.decode(errors="replace").strip()
        if not text:
            return
        parsed = progress.parse_git(text)
        if parsed is None:
            kept.append(text)
            return
        if on_progress is None:
            return
        try:
            on_progress(*parsed)
        except Exception:       # a broken display must not break git
            pass

    def read_err() -> None:
        buf = b""
        while chunk := proc.stderr.read1(8192):
            buf += chunk
            *parts, buf = re.split(rb"[\r\n]", buf)
            for p in parts:
                line(p)
        line(buf)

    readers = [threading.Thread(target=read_err, daemon=True),
               threading.Thread(target=lambda: out.append(proc.stdout.read()), daemon=True)]
    for t in readers:
        t.start()
    try:
        code = proc.wait(timeout)
    except subprocess.TimeoutExpired as exc:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()
        raise GitError(args, None, f"timed out after {timeout}s") from exc
    finally:
        if hook is not None:
            cancel.remove(hook)
        for t in readers:
            t.join(5)
    stdout = b"".join(out).decode(errors="replace")
    if cancel and cancel.cancelled and code != 0:
        raise Cancelled(args)
    if code != 0:
        raise GitError(args, code, "\n".join(kept) + "\n" + stdout)
    return subprocess.CompletedProcess(["git", *args], code, stdout, "\n".join(kept))


def is_repo(path: Path) -> bool:
    return (path / ".git").exists()


def origin_url(path: Path) -> str | None:
    proc = run(["config", "--get", "remote.origin.url"], cwd=path, check=False)
    url = proc.stdout.strip()
    return url or None


def clone(remote: str, dest: Path, branch: str | None = None,
          env: dict[str, str] | None = None, on_progress: OnProgress | None = None,
          cancel: progress.Cancel | None = None) -> None:
    """Clone into *dest*, which must be missing or an empty directory."""
    args = ["clone", "--recurse-submodules"]
    if branch:
        args += ["--branch", branch]
    if on_progress or cancel:
        args.append("--progress")
        run_reporting([*args, "--", remote, str(dest)], on_progress, timeout=CLONE_TIMEOUT, env=env,
                      cancel=cancel)
        return
    run([*args, "--", remote, str(dest)], timeout=CLONE_TIMEOUT, env=env)


def fetch(path: Path, env: dict[str, str] | None = None,
          on_progress: OnProgress | None = None, cancel: progress.Cancel | None = None) -> None:
    if on_progress or cancel:
        run_reporting(["fetch", "--prune", "--progress"], on_progress, cwd=path,
                      timeout=NETWORK_TIMEOUT, env=env, cancel=cancel)
        return
    run(["fetch", "--prune", "--quiet"], cwd=path, timeout=NETWORK_TIMEOUT, env=env)


def parse_status(text: str, in_progress: str | None = None) -> RepoStatus:
    """Parse `git status --porcelain=v2 --branch`."""
    branch: str | None = None
    upstream = None
    ahead = behind = changed = untracked = conflicted = 0
    initial = False
    for line in text.splitlines():
        if line.startswith("# branch.oid "):
            initial = line.endswith("(initial)")
        elif line.startswith("# branch.head "):
            head = line[len("# branch.head "):]
            branch = None if head == "(detached)" else head
        elif line.startswith("# branch.upstream "):
            upstream = line[len("# branch.upstream "):]
        elif line.startswith("# branch.ab "):
            a, b = line[len("# branch.ab "):].split()
            ahead, behind = int(a), abs(int(b))
        elif line.startswith(("1 ", "2 ")):
            changed += 1
        elif line.startswith("u "):
            conflicted += 1
        elif line.startswith("? "):
            untracked += 1
    return RepoStatus(branch=branch, upstream=upstream, ahead=ahead, behind=behind,
                      changed=changed, untracked=untracked, conflicted=conflicted,
                      in_progress=in_progress, initial=initial)


def _in_progress(path: Path) -> str | None:
    git_dir = Path(run(["rev-parse", "--absolute-git-dir"], cwd=path).stdout.strip())
    markers = [("rebase-merge", "rebase"), ("rebase-apply", "rebase"), ("MERGE_HEAD", "merge"),
               ("CHERRY_PICK_HEAD", "cherry-pick"), ("REVERT_HEAD", "revert"),
               ("BISECT_LOG", "bisect")]
    for marker, what in markers:
        if (git_dir / marker).exists():
            return what
    return None


def status(path: Path) -> RepoStatus:
    # --no-optional-locks: a background status must not rewrite the user's index.
    proc = run(["--no-optional-locks", "status", "--porcelain=v2", "--branch"], cwd=path)
    return parse_status(proc.stdout, _in_progress(path))


def fast_forward(path: Path) -> None:
    run(["merge", "--ff-only", "--quiet", "@{u}"], cwd=path)


def _upstream_target(path: Path, branch: str) -> tuple[str, str]:
    remote = run(["config", "--get", f"branch.{branch}.remote"], cwd=path).stdout.strip()
    merge = run(["config", "--get", f"branch.{branch}.merge"], cwd=path).stdout.strip()
    return remote, merge


def push(path: Path, branch: str, env: dict[str, str] | None = None,
         on_progress: OnProgress | None = None, cancel: progress.Cancel | None = None) -> None:
    """Push the current branch to its upstream. Never forced. Ending it midway
    is safe: the remote takes the whole update or none of it."""
    remote, merge = _upstream_target(path, branch)
    if on_progress or cancel:
        run_reporting(["push", "--progress", remote, f"HEAD:{merge}"], on_progress, cwd=path,
                      timeout=NETWORK_TIMEOUT, env=env, cancel=cancel)
        return
    run(["push", "--quiet", remote, f"HEAD:{merge}"], cwd=path, timeout=NETWORK_TIMEOUT, env=env)


def rebase_onto_upstream(path: Path) -> bool:
    """Replay local commits on the upstream. On any failure the rebase is
    aborted, so the repo is never left half-rebased. Returns success."""
    proc = run(["rebase", "--quiet", "@{u}"], cwd=path, check=False)
    if proc.returncode == 0:
        return True
    if _in_progress(path) == "rebase":
        run(["rebase", "--abort"], cwd=path)
    return False


def unpushed_count(path: Path) -> int:
    """Commits on any local branch that no remote-tracking branch contains."""
    proc = run(["rev-list", "--count", "--branches", "--not", "--remotes"], cwd=path, check=False)
    try:
        return int(proc.stdout.strip() or 0)
    except ValueError:
        return 0


def commit_all(path: Path, message: str) -> bool:
    """Stage everything (respecting .gitignore) and commit. False if nothing
    to commit."""
    run(["add", "-A"], cwd=path)
    if run(["diff", "--cached", "--quiet"], cwd=path, check=False).returncode == 0:
        return False
    run(["commit", "--quiet", "-m", message], cwd=path)
    return True
