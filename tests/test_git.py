"""Real git against throwaway local bare repos."""

import shutil
from pathlib import Path

import pytest

from arboretum import engine, gitops, progress
from arboretum.syncrules import Mode
from arboretum.tree import Entry

from .conftest import git


def clone_to(remote, root: Path, rel: str) -> Entry:
    e = Entry(rel, remote.url)
    r = engine.get(root, e)
    assert r.outcome == "ok", r.message
    return e


def test_status_parse_of_real_repo(make_remote, tmp_path):
    rem = make_remote()
    e = clone_to(rem, tmp_path / "root", "a/repo")
    repo = tmp_path / "root/a/repo"
    (repo / "new.txt").write_text("x")
    (repo / "README").write_text("changed")
    s = gitops.status(repo)
    assert s.branch == "main" and s.upstream == "origin/main"
    assert s.changed == 1 and s.untracked == 1 and not s.in_progress
    assert e.path == "a/repo"


def test_get_into_placeholder_and_failure_keeps_placeholder(make_remote, tmp_path):
    root = tmp_path / "root"
    (root / "x").mkdir(parents=True)
    bad = engine.get(root, Entry("x", str(tmp_path / "nope.git")))
    assert bad.outcome == "error"
    assert (root / "x").is_dir() and not any((root / "x").iterdir())


def test_sync_fast_forwards(make_remote, tmp_path):
    rem = make_remote()
    root = tmp_path / "root"
    e = clone_to(rem, root, "r")
    rem.push_change("f.txt", "1")
    r = engine.sync_repo(root, e, Mode.SYNC, "m")
    assert r.outcome == "ok" and r.actions == ["fast-forward"]
    assert gitops.status(root / "r").behind == 0


def test_pull_mode_never_pushes(make_remote, tmp_path):
    rem = make_remote()
    root = tmp_path / "root"
    e = clone_to(rem, root, "r")
    (root / "r/local.txt").write_text("l")
    git("add", ".", cwd=root / "r")
    git("commit", "-qm", "local", cwd=root / "r")
    rem.push_change("f.txt", "1")
    before = rem.head()
    r = engine.sync_repo(root, e, Mode.PULL, "m")
    assert r.outcome == "ok" and r.actions == ["rebase"], r.message
    assert rem.head() == before                         # local commit stays local
    st = gitops.status(root / "r")
    assert (st.ahead, st.behind) == (1, 0)


def test_push_mode_only_pushes(make_remote, tmp_path):
    # D71: local commits go out; the remote's never come in.
    rem = make_remote()
    root = tmp_path / "root"
    e = clone_to(rem, root, "r")
    (root / "r/local.txt").write_text("l")
    git("add", ".", cwd=root / "r")
    git("commit", "-qm", "local", cwd=root / "r")
    r = engine.sync_repo(root, e, Mode.PUSH, "m")
    assert r.outcome == "ok" and r.actions == ["push"], r.message
    assert rem.head() == git("rev-parse", "HEAD", cwd=root / "r")
    rem.push_change("f.txt", "1")
    mine = git("rev-parse", "HEAD", cwd=root / "r")
    r = engine.sync_repo(root, e, Mode.PUSH, "m")
    assert r.outcome == "ok" and r.actions == [], r.message
    assert git("rev-parse", "HEAD", cwd=root / "r") == mine          # nothing pulled
    (root / "r/more.txt").write_text("m")
    git("add", ".", cwd=root / "r")
    git("commit", "-qm", "more", cwd=root / "r")
    theirs = rem.head()
    r = engine.sync_repo(root, e, Mode.PUSH, "m")
    assert r.outcome == "attention" and r.actions == [], r.message  # diverged: no rebase, no push
    assert rem.head() == theirs
    assert (gitops.status(root / "r").ahead, gitops.status(root / "r").behind) == (1, 1)


def test_sync_level_pushes_and_rebases(make_remote, tmp_path):
    rem = make_remote()
    root = tmp_path / "root"
    e = clone_to(rem, root, "r")
    (root / "r/mine.txt").write_text("m")
    git("add", ".", cwd=root / "r")
    git("commit", "-qm", "mine", cwd=root / "r")
    rem.push_change("theirs.txt", "t")
    r = engine.sync_repo(root, e, Mode.SYNC, "m")
    assert r.outcome == "ok", r.message
    assert r.actions == ["rebase", "push"]
    assert rem.head() == git("rev-parse", "HEAD", cwd=root / "r")


def test_conflict_aborts_rebase_and_changes_nothing(make_remote, tmp_path):
    rem = make_remote()
    root = tmp_path / "root"
    e = clone_to(rem, root, "r")
    (root / "r/README").write_text("mine\n")
    git("commit", "-qam", "mine", cwd=root / "r")
    local_head = git("rev-parse", "HEAD", cwd=root / "r")
    rem.push_change("README", "theirs\n")
    remote_head = rem.head()
    r = engine.sync_repo(root, e, Mode.SYNC, "m")
    assert r.outcome == "attention" and r.needs_user
    assert git("rev-parse", "HEAD", cwd=root / "r") == local_head
    assert gitops.status(root / "r").in_progress is None
    assert rem.head() == remote_head


def test_commit_mode_commits_and_pushes(make_remote, tmp_path):
    rem = make_remote()
    root = tmp_path / "root"
    e = clone_to(rem, root, "r")
    (root / "r/notes.txt").write_text("n")
    r = engine.sync_repo(root, e, Mode.COMMIT, "desk")
    assert r.actions == ["commit", "push"], r.message
    assert "Arboretum auto-commit (desk)" in git("log", "-1", "--format=%s", cwd=rem.bare)
    (root / "r/notes.txt").write_text("n2")
    r = engine.sync_repo(root, e, Mode.COMMIT, "desk", message="Notes from the laptop")
    assert r.actions == ["commit", "push"], r.message
    assert git("log", "-1", "--format=%s", cwd=rem.bare) == "Notes from the laptop"


def test_uncommitted_changes_elsewhere_do_not_block_a_pull(make_remote, tmp_path):
    # D54: the remote changed other files; the edit stays, the pull happens.
    rem = make_remote()
    root = tmp_path / "root"
    e = clone_to(rem, root, "r")
    (root / "r/README").write_text("editing\n")
    rem.push_change("other.txt", "o")
    r = engine.sync_repo(root, e, Mode.SYNC, "m")
    assert r.outcome == "ok" and r.actions == ["fast-forward"], r.message
    assert (root / "r/README").read_text() == "editing\n"
    assert (root / "r/other.txt").read_text() == "o"


def test_a_pull_that_would_overwrite_an_edit_changes_nothing(make_remote, tmp_path):
    rem = make_remote()
    root = tmp_path / "root"
    e = clone_to(rem, root, "r")
    head = git("rev-parse", "HEAD", cwd=root / "r")
    (root / "r/README").write_text("editing\n")
    rem.push_change("README", "theirs\n")
    r = engine.sync_repo(root, e, Mode.SYNC, "m")
    assert r.outcome == "attention" and r.needs_user and "editing" in r.message
    assert (root / "r/README").read_text() == "editing\n"
    assert git("rev-parse", "HEAD", cwd=root / "r") == head


def test_local_commits_are_pushed_while_files_are_being_edited(make_remote, tmp_path):
    rem = make_remote()
    root = tmp_path / "root"
    e = clone_to(rem, root, "r")
    (root / "r/a.txt").write_text("a")
    git("add", "a.txt", cwd=root / "r")
    git("commit", "-qm", "a", cwd=root / "r")
    (root / "r/README").write_text("still editing\n")
    r = engine.sync_repo(root, e, Mode.SYNC, "m")
    assert r.actions == ["push"], r.message
    assert rem.head() == git("rev-parse", "HEAD", cwd=root / "r")
    assert (root / "r/README").read_text() == "still editing\n"


def test_sync_never_clones(make_remote, tmp_path):
    # D54: downloading is Getir's job, also for the timer.
    rem = make_remote()
    root = tmp_path / "root"
    r = engine.sync_repo(root, Entry("deep/r", rem.url), Mode.SYNC, "m")
    assert r.outcome == "skipped" and r.actions == []
    assert not (root / "deep/r").exists()


def test_scrub_hides_tokens():
    assert gitops.scrub("fatal: https://x:ghp_abc@github.com/o/r") == "fatal: https://github.com/o/r"


# ---- progress while git transfers (D47) ----------------------------------

def test_clone_and_push_report_progress(make_remote, tmp_path):
    rem = make_remote()
    for i in range(30):
        rem.commit(f"f{i}.txt", "x" * 2000 * i, f"c{i}")
    git("push", "-q", "origin", "main", cwd=rem.work)
    events = []
    e = Entry("a/repo", "file://" + str(rem.bare))      # file:// makes git transfer a pack
    r = engine.get(tmp_path / "root", e, report=events.append)
    assert r.outcome == "ok", r.message
    assert events[0] == progress.Progress(progress.CLONE, "a/repo")
    got = [p for p in events if p.phase == "Receiving objects"]
    assert got and got[-1].percent == 100 and all(p.step == progress.CLONE for p in got)
    repo = tmp_path / "root/a/repo"
    (repo / "new.txt").write_text("y" * 50000)
    git("add", ".", cwd=repo)
    git("commit", "-qm", "mine", cwd=repo)
    events.clear()
    r = engine.sync_repo(tmp_path / "root", e, Mode.SYNC, "m", report=events.append)
    assert r.outcome == "ok" and "push" in r.actions, r.message
    steps = {p.step for p in events}
    assert {progress.FETCH, progress.PUSH} <= steps
    assert any(p.phase == "Writing objects" and p.percent == 100 for p in events)


def test_reporting_keeps_errors_and_survives_a_broken_display(tmp_path):
    def broken(*_a):
        raise RuntimeError("display gone")
    with pytest.raises(gitops.GitError) as err:
        gitops.run_reporting(["clone", "--progress", "file://" + str(tmp_path / "nope"),
                              str(tmp_path / "x")], broken)
    assert "does not appear to be a git repository" in err.value.output or \
        "not found" in err.value.output.lower() or "fatal" in err.value.output
    with pytest.raises(gitops.GitError, match="timed out"):
        gitops.run_reporting(["-c", "alias.wait=!sleep 5", "wait"], broken, timeout=1)


# ---- stopping a run (D56) --------------------------------------------------

def test_cancel_runs_hooks_now_and_later():
    c = progress.Cancel()
    seen = []
    key = c.add(lambda: seen.append("a"))
    c.add(lambda: seen.append("b"))
    c.remove(key)
    c.cancel()
    assert c.cancelled and seen == ["b"]
    c.add(lambda: seen.append("late"))          # added after the stop: runs at once
    assert seen == ["b", "late"]


def test_stopping_a_clone_leaves_the_placeholder_empty(make_remote, tmp_path):
    # Stopped as the clone starts: git is spawned and its process group ended.
    # (A local clone is too quick to hit mid-transfer reliably; git's own
    # cleanup of a half clone was checked by hand with a 240 MB repo.)
    rem = make_remote()
    root = tmp_path / "root"
    (root / "r").mkdir(parents=True)
    cancel = progress.Cancel()

    def report(p):
        if p.step == progress.CLONE:
            cancel.cancel()
    r = engine.get(root, Entry("r", rem.url), report=report, cancel=cancel)
    assert (r.outcome, r.message) == ("skipped", engine.STOPPED)
    assert (root / "r").is_dir() and not any((root / "r").iterdir())


def test_stopped_runs_skip_what_has_not_started(make_remote, tmp_path):
    rem = make_remote()
    root = tmp_path / "root"
    e = clone_to(rem, root, "r")
    rem.push_change("f.txt", "1")
    cancel = progress.Cancel()
    cancel.cancel()
    r = engine.sync_repo(root, e, Mode.SYNC, "m", cancel=cancel)
    assert (r.outcome, r.message, r.actions) == ("skipped", engine.STOPPED, [])
    assert gitops.status(root / "r").behind == 0       # not even fetched
    r = engine.get(root, Entry("other", rem.url), cancel=cancel)
    assert r.outcome == "skipped" and not (root / "other").exists()


def test_check_only_looks_at_the_remote(make_remote, tmp_path):
    # D60: a fetch; the branch, the user's commit and edits stay as they are.
    rem = make_remote()
    root = tmp_path / "root"
    e = clone_to(rem, root, "r")
    (root / "r/mine.txt").write_text("m")
    git("add", "mine.txt", cwd=root / "r")
    git("commit", "-qm", "mine", cwd=root / "r")
    (root / "r/README").write_text("editing\n")
    head = git("rev-parse", "HEAD", cwd=root / "r")
    rem.push_change("theirs.txt", "t")
    remote_before = rem.head()
    r = engine.check_repo(root, e)
    assert (r.outcome, r.actions) == ("ok", [])
    st = gitops.status(root / "r")
    assert (st.behind, st.ahead, st.changed) == (1, 1, 1)
    assert git("rev-parse", "HEAD", cwd=root / "r") == head
    assert (root / "r/README").read_text() == "editing\n" and not (root / "r/theirs.txt").exists()
    assert rem.head() == remote_before
    assert engine.check_repo(root, Entry("missing", rem.url)).outcome == "skipped"


def test_a_half_clone_left_behind_goes_to_the_trash(make_remote, tmp_path, monkeypatch):
    # Windows ends git hard (D88) and a timeout does everywhere: git cannot
    # clean up, so the engine moves its leftovers to the trash.
    rem = make_remote()
    root = tmp_path / "root"
    (root / "r").mkdir(parents=True)
    trashed = []
    monkeypatch.setattr(engine, "discard", lambda p: (trashed.append(p.name), shutil.rmtree(p)))

    def half_clone(remote, dest, *a, **k):
        (dest / ".git").mkdir()
        raise gitops.GitError(["clone"], None, "timed out after 3600s")
    monkeypatch.setattr(gitops, "clone", half_clone)
    r = engine.get(root, Entry("r", rem.url))
    assert r.outcome != "ok" and trashed == ["r"]
    assert (root / "r").is_dir() and not any((root / "r").iterdir())
