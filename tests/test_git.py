"""Real git against throwaway local bare repos."""

from pathlib import Path

from arboretum import engine, gitops
from arboretum.levels import Level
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


def test_sync_level_fast_forwards(make_remote, tmp_path):
    rem = make_remote()
    root = tmp_path / "root"
    e = clone_to(rem, root, "r")
    rem.push_change("f.txt", "1")
    r = engine.sync_repo(root, e, Level.SYNC, "m")
    assert r.outcome == "ok" and r.actions == ["fast-forward"]
    assert gitops.status(root / "r").behind == 0


def test_free_level_does_nothing(make_remote, tmp_path):
    rem = make_remote()
    root = tmp_path / "root"
    e = clone_to(rem, root, "r")
    (root / "r/local.txt").write_text("l")
    git("add", ".", cwd=root / "r")
    git("commit", "-qm", "local", cwd=root / "r")
    rem.push_change("f.txt", "1")
    before = rem.head()
    r = engine.sync_repo(root, e, Level.FREE, "m")
    assert r.outcome == "skipped" and r.actions == []
    assert rem.head() == before
    assert gitops.status(root / "r").behind == 0       # not even fetched


def test_sync_level_pushes_and_rebases(make_remote, tmp_path):
    rem = make_remote()
    root = tmp_path / "root"
    e = clone_to(rem, root, "r")
    (root / "r/mine.txt").write_text("m")
    git("add", ".", cwd=root / "r")
    git("commit", "-qm", "mine", cwd=root / "r")
    rem.push_change("theirs.txt", "t")
    r = engine.sync_repo(root, e, Level.SYNC, "m")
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
    r = engine.sync_repo(root, e, Level.SYNC, "m")
    assert r.outcome == "attention" and r.needs_user
    assert git("rev-parse", "HEAD", cwd=root / "r") == local_head
    assert gitops.status(root / "r").in_progress is None
    assert rem.head() == remote_head


def test_autocommit_level_commits_and_pushes(make_remote, tmp_path):
    rem = make_remote()
    root = tmp_path / "root"
    e = clone_to(rem, root, "r")
    (root / "r/notes.txt").write_text("n")
    r = engine.sync_repo(root, e, Level.AUTOCOMMIT, "desk")
    assert r.actions == ["commit", "push"], r.message
    assert "Arboretum auto-commit (desk)" in git("log", "-1", "--format=%s", cwd=rem.bare)


def test_uncommitted_changes_block_pull_at_sync_level(make_remote, tmp_path):
    rem = make_remote()
    root = tmp_path / "root"
    e = clone_to(rem, root, "r")
    (root / "r/README").write_text("editing\n")
    rem.push_change("other.txt", "o")
    r = engine.sync_repo(root, e, Level.SYNC, "m")
    assert r.outcome == "attention" and "uncommitted" in r.message
    assert (root / "r/README").read_text() == "editing\n"


def test_sync_clones_missing_repo(make_remote, tmp_path):
    rem = make_remote()
    root = tmp_path / "root"
    r = engine.sync_repo(root, Entry("deep/r", rem.url), Level.SYNC, "m")
    assert r.actions == ["clone"]
    assert gitops.is_repo(root / "deep/r")


def test_scrub_hides_tokens():
    assert gitops.scrub("fatal: https://x:ghp_abc@github.com/o/r") == "fatal: https://github.com/o/r"
