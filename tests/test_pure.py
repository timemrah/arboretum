import pytest

from arboretum import levels, paths, progress, remotes
from arboretum.levels import Level
from arboretum.syncrules import Action, RepoStatus, next_action
from arboretum.tree import Entry, Tree, TreeError, diff, merge3

# ---- paths ---------------------------------------------------------------

@pytest.mark.parametrize("bad", ["", "/abs", "a/../b", "..", "a//b", "a/", "./a", "a/.git/x", "a\\b"])
def test_bad_paths_rejected(bad):
    with pytest.raises(paths.PathError):
        paths.check(bad)


def test_path_helpers():
    assert paths.ancestors("a/b/c") == ["a", "a/b"]
    assert paths.is_within("a/b", "a") and not paths.is_within("ab", "a")
    assert paths.rebase("a/b/c", "a/b", "x") == "x/c"


# ---- remotes -------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "https://github.com/Owner/Repo.git",
    "https://github.com/owner/repo",
    "git@github.com:owner/repo.git",
    "ssh://git@github.com/owner/repo.git",
    "https://user:secret@github.com/owner/repo.git/",
])
def test_same_github_repo(url):
    assert remotes.key(url) == "github.com/owner/repo"


def test_other_hosts_keep_case_and_local_paths():
    assert remotes.key("me@server:/srv/git/Proj.git") == "server/srv/git/Proj"
    assert remotes.key("/srv/repos/x.git") == "file:/srv/repos/x"
    assert not remotes.same("git@a.com:o/r", "git@b.com:o/r")


def test_redact_removes_credentials():
    assert remotes.redact("https://u:tok@github.com/o/r.git") == "https://github.com/o/r.git"
    assert remotes.repo_name("git@github.com:o/my-site.git") == "my-site"


# ---- tree ----------------------------------------------------------------

def sample() -> Tree:
    t = Tree(root_hint="~/P")
    t.place("WEB/site", "https://github.com/o/site.git")
    t.place("DESKTOP/app", "https://github.com/o/app.git")
    t.add_folder("TEST")
    return t


def test_json_roundtrip_and_minimal_folders():
    t = sample()
    t.add_folder("WEB")          # implied by WEB/site, must not be listed
    data = t.to_json()
    assert data["folders"] == ["TEST"]
    assert [e["path"] for e in data["entries"]] == ["DESKTOP/app", "WEB/site"]
    back = Tree.loads(t.dumps())
    assert back.content_hash() == t.content_hash()
    assert back.all_folders() == {"WEB", "DESKTOP", "TEST"}


@pytest.mark.parametrize("bad", [
    '{"format": "x"}',
    '{"format": "arboretum-tree", "version": 99}',
    '{"format": "arboretum-tree", "version": 1, "entries": [{"path": "../etc", "remote": "r"}]}',
    '{"format": "arboretum-tree", "version": 1, "entries": [{"path": "a", "remote": ""}]}',
    '{"format": "arboretum-tree", "version": 1, '
    '"entries": [{"path": "a", "remote": "r"}], "folders": ["a/b"]}',
    "not json",
])
def test_malformed_trees_rejected(bad):
    with pytest.raises(TreeError):
        Tree.loads(bad)


def test_tree_file_never_keeps_credentials():
    t = Tree.loads('{"format": "arboretum-tree", "version": 1, '
                   '"entries": [{"path": "a", "remote": "https://u:tok@github.com/o/a.git"}]}')
    assert "tok" not in t.dumps()


def test_place_rules():
    t = sample()
    with pytest.raises(TreeError):
        t.place("WEB/site", "x")            # taken
    with pytest.raises(TreeError):
        t.place("WEB/site/inner", "x")      # inside a repo
    with pytest.raises(TreeError):
        t.place("WEB", "x")                 # is a folder


def test_move_folder_moves_everything_and_keeps_parent():
    t = sample()
    t.place("WEB/MY/blog", "https://github.com/o/blog.git")
    t.move("WEB/MY", "DESKTOP/MY")
    assert "DESKTOP/MY/blog" in t.entries
    assert "WEB" in t.all_folders()          # WEB still holds site
    t.move("WEB/site", "TEST/site")
    assert "WEB" in t.all_folders()          # emptied category is kept


def test_remove_keeps_category():
    t = sample()
    t.remove("DESKTOP/app")
    assert "DESKTOP" in t.all_folders()
    t.remove("DESKTOP")
    assert "DESKTOP" not in t.all_folders()


def test_diff_detects_moves_and_changes():
    a = sample()
    b = a.copy()
    b.move("WEB/site", "SITES/site")
    b.remove("DESKTOP/app")
    b.place("NEW/x", "https://github.com/o/x.git")
    ch = diff(a, b)
    assert [(o.path, n.path) for o, n in ch.moved] == [("WEB/site", "SITES/site")]
    assert [e.path for e in ch.removed] == ["DESKTOP/app"]
    assert [e.path for e in ch.added] == ["NEW/x"]


def test_merge3_combines_independent_changes():
    base = sample()
    ours, theirs = base.copy(), base.copy()
    ours.place("WEB/blog", "https://github.com/o/blog.git")
    theirs.remove("DESKTOP/app")
    theirs.add_folder("PYTHON")
    merged, conflicts = merge3(base, ours, theirs)
    assert not conflicts
    assert set(merged.entries) == {"WEB/site", "WEB/blog"}
    assert "PYTHON" in merged.all_folders()


def test_merge3_conflict_keeps_ours():
    base = sample()
    ours, theirs = base.copy(), base.copy()
    ours.entries["WEB/site"] = Entry("WEB/site", "https://github.com/o/ours.git")
    theirs.entries["WEB/site"] = Entry("WEB/site", "https://github.com/o/theirs.git")
    merged, conflicts = merge3(base, ours, theirs)
    assert [c.path for c in conflicts] == ["WEB/site"]
    assert merged.entries["WEB/site"].remote.endswith("ours.git")


def test_stamp_chains_revisions():
    t = sample()
    t.stamp("desk")
    first = t.revision.id
    t.stamp("desk")
    assert t.revision.parent == first


# ---- levels --------------------------------------------------------------

def test_levels_inherit_and_override():
    s = {"": {"level": "L0"}, "WEB": {"level": "L2", "trigger": "manual"}, "WEB/site": {"level": "L3"}}
    e = levels.resolve(s, "WEB/site")
    assert e.level == Level.AUTOCOMMIT and e.trigger == "manual" and e.trigger_from == "WEB"
    assert levels.resolve(s, "DESKTOP/app").level == Level.FREE
    assert levels.resolve({}, "x").trigger == "auto"
    assert levels.one_shot(Level.FREE) == Level.SYNC
    assert levels.one_shot(Level.AUTOCOMMIT) == Level.AUTOCOMMIT
    assert levels.rebase_keys(s, "WEB", "SITES")["SITES/site"] == {"level": "L3"}


# ---- sync rules ----------------------------------------------------------

def st(**kw) -> RepoStatus:
    base = dict(branch="main", upstream="origin/main")
    base.update(kw)
    return RepoStatus(**base)


@pytest.mark.parametrize("level,status,expected", [
    (Level.FREE, st(behind=1), Action.DONE),
    (Level.SYNC, st(behind=2), Action.FAST_FORWARD),
    (Level.SYNC, st(behind=1, changed=1), Action.REPORT),
    (Level.SYNC, st(behind=1, untracked=3), Action.FAST_FORWARD),
    (Level.SYNC, st(ahead=1), Action.PUSH),
    (Level.SYNC, st(ahead=1, behind=1), Action.REBASE),
    (Level.SYNC, st(changed=1, ahead=1), Action.REPORT),
    (Level.AUTOCOMMIT, st(changed=1), Action.COMMIT),
    (Level.AUTOCOMMIT, st(untracked=1), Action.COMMIT),
    (Level.SYNC, st(in_progress="rebase"), Action.REPORT),
    (Level.SYNC, st(branch=None), Action.REPORT),
    (Level.SYNC, st(upstream=None, ahead=0), Action.REPORT),
    (Level.SYNC, st(), Action.DONE),
])
def test_next_action(level, status, expected):
    assert next_action(level, status).action == expected


def test_autocommit_happens_once_per_run():
    assert next_action(Level.AUTOCOMMIT, st(untracked=1), committed=True).action != Action.COMMIT


def test_retired_pull_only_level_reads_as_free():
    # D44: a config written before the change may still say L1. Reading it as
    # Free stops automatic work instead of starting to push.
    assert levels.resolve({"WEB": {"level": "L1"}}, "WEB/site").level == Level.FREE
    with pytest.raises(ValueError):
        Level.parse("L1")                      # cannot be chosen any more
    assert [lv.label for lv in Level] == ["L0", "L2", "L3"]


# ---- git progress lines (D47) --------------------------------------------

@pytest.mark.parametrize("line, want", [
    ("Receiving objects:  45% (450/1000), 12.34 MiB | 5.00 MiB/s",
     ("Receiving objects", 45, "12.34 MiB | 5.00 MiB/s")),
    ("Receiving objects: 100% (1000/1000), 12.34 MiB | 5.00 MiB/s, done.",
     ("Receiving objects", 100, "12.34 MiB | 5.00 MiB/s")),
    ("Resolving deltas: 100% (5/5), done.", ("Resolving deltas", 100, "")),
    ("Writing objects:   7% (1/14)", ("Writing objects", 7, "")),
    ("remote: Counting objects:  50% (1/2)", ("remote", 50, "")),
    ("remote: Total 3 (delta 0), reused 0 (delta 0)", None),
    ("fatal: repository 'x' not found", None),
    ("To github.com:someone/site.git", None),
])
def test_git_progress_lines(line, want):
    assert progress.parse_git(line) == want
