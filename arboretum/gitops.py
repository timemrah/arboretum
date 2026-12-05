"""Thin wrapper over the git CLI (D9).

Every call runs non-interactively: git must never wait for a password on a
terminal nobody is looking at. Output is parsed in the C locale.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from arboretum.syncrules import RepoStatus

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


def is_repo(path: Path) -> bool:
    return (path / ".git").exists()


def origin_url(path: Path) -> str | None:
    proc = run(["config", "--get", "remote.origin.url"], cwd=path, check=False)
    url = proc.stdout.strip()
    return url or None


def clone(remote: str, dest: Path, branch: str | None = None,
          env: dict[str, str] | None = None) -> None:
    """Clone into *dest*, which must be missing or an empty directory."""
    args = ["clone", "--recurse-submodules"]
    if branch:
        args += ["--branch", branch]
    args += ["--", remote, str(dest)]
    run(args, timeout=CLONE_TIMEOUT, env=env)


def fetch(path: Path, env: dict[str, str] | None = None) -> None:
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


def push(path: Path, branch: str, env: dict[str, str] | None = None) -> None:
    """Push the current branch to its upstream. Never forced."""
    remote, merge = _upstream_target(path, branch)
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
