import json

import pytest

from arboretum import engine, levels, paths, progress, remotes
from arboretum.levels import Level
from arboretum.syncrules import Action, Mode, RepoStatus, mode_for, next_action, overview, signals, tally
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
    s = {"": {"level": "L0"}, "WEB": {"level": "L2"}, "WEB/site": {"level": "L3"}}
    e = levels.resolve(s, "WEB/site")
    assert e.level == Level.AUTOCOMMIT and e.level_from == "WEB/site"
    assert levels.resolve(s, "WEB/blog").level == Level.SYNC
    assert levels.resolve(s, "DESKTOP/app").level == Level.FREE
    assert levels.resolve({}, "x") == levels.Effective(Level.FREE, None)
    assert levels.rebase_keys(s, "WEB", "SITES")["SITES/site"] == {"level": "L3"}


def test_old_triggers_migrate_to_what_the_timer_did():
    # D54: the trigger is gone; a level under "manual" never ran by itself.
    old = {"": {"level": "L2"}, "WEB": {"trigger": "manual"}, "WEB/site": {"trigger": "auto"},
           "DESK": {"level": "L3", "trigger": "manual"}, "DATA": {"level": "L3"}}
    new = levels.migrate(old)
    assert new == {"": {"level": "L2"}, "WEB": {"level": "L0"}, "WEB/site": {"level": "L2"},
                   "DESK": {"level": "L0"}, "DATA": {"level": "L3"}}
    for path in ("", "WEB", "WEB/x", "WEB/site/y", "DESK/a", "DATA/b", "OTHER"):
        assert all("trigger" not in v for v in new.values())
        assert levels.resolve(new, path).level in (Level.FREE, Level.SYNC, Level.AUTOCOMMIT)
    assert levels.migrate(new) is new            # nothing left to migrate


# ---- sync rules ----------------------------------------------------------

def st(**kw) -> RepoStatus:
    base = dict(branch="main", upstream="origin/main")
    base.update(kw)
    return RepoStatus(**base)


@pytest.mark.parametrize("mode,status,expected", [
    (Mode.SYNC, st(behind=2), Action.FAST_FORWARD),
    (Mode.SYNC, st(behind=1, changed=1), Action.FAST_FORWARD),     # git refuses if it would overwrite
    (Mode.SYNC, st(behind=1, untracked=3), Action.FAST_FORWARD),
    (Mode.SYNC, st(ahead=1), Action.PUSH),
    (Mode.SYNC, st(ahead=1, changed=1), Action.PUSH),               # a push leaves the files alone
    (Mode.SYNC, st(ahead=1, behind=1), Action.REBASE),
    (Mode.SYNC, st(ahead=1, behind=1, changed=1), Action.REPORT),   # rebase needs a clean tree
    (Mode.SYNC, st(ahead=1, behind=1, untracked=1), Action.REBASE),
    (Mode.PULL, st(behind=1), Action.FAST_FORWARD),
    (Mode.PULL, st(ahead=1), Action.DONE),                          # pull never pushes
    (Mode.PULL, st(ahead=1, behind=1), Action.REBASE),
    (Mode.PULL, st(changed=1), Action.DONE),                        # nor commits
    (Mode.PUSH, st(ahead=2), Action.PUSH),
    (Mode.PUSH, st(ahead=1, changed=1), Action.PUSH),               # edits stay where they are
    (Mode.PUSH, st(behind=1), Action.DONE),                         # push never pulls
    (Mode.PUSH, st(ahead=1, behind=1), Action.REPORT),              # nor rebases
    (Mode.PUSH, st(changed=1, untracked=1), Action.DONE),           # nor commits
    (Mode.PUSH, st(upstream=None, ahead=1), Action.REPORT),
    (Mode.COMMIT, st(changed=1), Action.COMMIT),
    (Mode.COMMIT, st(untracked=1), Action.COMMIT),
    (Mode.SYNC, st(in_progress="rebase"), Action.REPORT),
    (Mode.SYNC, st(branch=None), Action.REPORT),
    (Mode.SYNC, st(upstream=None, ahead=0), Action.REPORT),
    (Mode.SYNC, st(), Action.DONE),
])
def test_next_action(mode, status, expected):
    assert next_action(mode, status).action == expected


def test_commit_happens_once_per_run():
    assert next_action(Mode.COMMIT, st(untracked=1), committed=True).action != Action.COMMIT


def test_automatic_setting_names_the_timer_run():
    assert mode_for(Level.FREE) is None
    assert mode_for(Level.SYNC) == Mode.SYNC and mode_for(Level.AUTOCOMMIT) == Mode.COMMIT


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


def test_signals_and_folder_tally():
    # D60: what a repo has waiting, and which repos below a folder have it.
    a = st(behind=2)
    b = st(ahead=1, changed=1, untracked=2)
    c = st()
    assert signals(a).incoming == 2 and not signals(a).outgoing and signals(a).any
    assert (signals(b).outgoing, signals(b).changed) == (1, 3) and not signals(c).any
    statuses = {"WEB/a": a, "WEB/sub/b": b, "WEBX/c": c, "DESK/d": st(behind=1)}
    assert tally(statuses, "WEB") == {"incoming": ["WEB/a"], "outgoing": ["WEB/sub/b"],
                                      "changed": ["WEB/sub/b"]}
    assert tally(statuses, "")["incoming"] == ["DESK/d", "WEB/a"]
    assert tally(statuses, "WEBX") == {"incoming": [], "outgoing": [], "changed": []}



def test_overview_of_every_downloaded_repo():
    # D65: the whole tree at a glance; problems are what a sync cannot settle.
    statuses = {"WEB/a": st(behind=2), "WEB/b": st(ahead=1, untracked=1), "DESK/c": st(),
                "DESK/d": st(conflicted=1, in_progress="rebase"), "DESK/e": st(upstream=None),
                "DESK/f": st()}
    ov = overview(statuses, failed={"DESK/f", "GONE/x"})
    assert ov.total == 6 and not ov.in_sync
    assert (ov.incoming, ov.outgoing) == (["WEB/a"], ["WEB/b"])
    assert ov.changed == ["DESK/d", "WEB/b"]
    assert ov.unpublished == ["DESK/e"]                      # waits, but is no problem (D94)
    assert ov.problems == ["DESK/d", "DESK/f"]               # a repo not on disk is not counted
    assert "DESK/c" not in ov.waiting and len(ov.waiting) == 5
    clean = overview({"x": st(), "y": st()})
    assert clean.in_sync and clean.total == 2 and clean.waiting == []
    assert overview({}).in_sync and overview({}).total == 0


@pytest.mark.parametrize("message, now, still", [
    ("unresolved conflicts", st(conflicted=1), True),
    ("unresolved conflicts", st(), False),                       # settled in a terminal
    ("rebase in progress", st(ahead=1), False),                  # what is left, a sync pushes
    ("conflicts with remote changes; rebase aborted, nothing changed", st(ahead=1, behind=1), True),
    ("new commits change files you are editing; nothing changed", st(behind=1, changed=1), True),
    ("new commits change files you are editing; nothing changed", st(changed=1), False),
    ("push failed: hook declined", st(ahead=1), True),
    ("push failed: hook declined", st(), False),
    ("push: login to the remote failed", st(ahead=1), True),
    ("commit failed: hook", st(changed=1), True),
    ("commit failed: hook", st(), False),
    ("fetch: login to the remote failed", st(), True),           # only the remote can tell
    ("fetch failed: no network", st(), True),
    ("branch has no upstream", st(upstream=None), False),        # never a warning (D94)
])
def test_a_warning_ends_when_its_cause_does(message, now, still):
    # D95: the saved result of the last sync is checked against the repo as it is.
    assert engine.still_failed(engine.ATTENTION, message, now) is still
    assert not engine.still_failed(engine.OK, message, now)


def test_check_and_sync_keep_their_own_schedules():
    from arboretum.syncrules import due
    assert due(0, None, None, 15, 60) == (True, True)            # at start: both
    assert due(10 * 60, 0, 0, 15, 60) == (False, False)
    assert due(15 * 60, 0, 0, 15, 60) == (True, False)
    assert due(60 * 60, 50 * 60, 0, 15, 60) == (False, True)


def test_favorites_roundtrip_move_and_bad_paths():
    t = Tree()
    t.place("WEB/site", "https://github.com/u/site")
    t.add_folder("DESKTOP")
    assert t.add_favorite("WEB/site") and t.add_favorite("DESKTOP") and t.add_favorite("WEB/site/src")
    assert not t.add_favorite("DESKTOP")
    t.move_favorite("DESKTOP", 0)
    assert t.favorites == ["DESKTOP", "WEB/site", "WEB/site/src"]
    t.move("WEB", "SITES")
    assert t.favorites == ["DESKTOP", "SITES/site", "SITES/site/src"]
    back = Tree.loads(t.dumps())
    assert back.favorites == t.favorites and back.content_hash() == t.content_hash()
    t.drop_favorites("SITES")
    assert t.favorites == ["DESKTOP"]
    # A bad star is skipped, the tree still loads; older files have none.
    data = json.loads(back.dumps())
    data["favorites"] = ["../etc", ".git", 7, "DESKTOP"]
    assert Tree.from_json(data).favorites == ["DESKTOP"]
    del data["favorites"]
    assert Tree.from_json(data).favorites == []


def test_failed_move_leaves_favorites():
    t = Tree()
    t.place("a", "https://github.com/u/a")
    t.place("b", "https://github.com/u/b")
    t.add_favorite("a")
    with pytest.raises(TreeError):
        t.move("a", "b/a")
    assert t.favorites == ["a"]


def test_merge_favorites_both_sides():
    base, ours, theirs = Tree(), Tree(), Tree()
    base.favorites = ["A", "B", "C"]
    ours.favorites = ["C", "A", "D"]          # dropped B, added D, reordered
    theirs.favorites = ["A", "B", "E"]        # dropped C, added E
    merged, _ = merge3(base, ours, theirs)
    assert merged.favorites == ["A", "D", "E"]
