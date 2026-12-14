"""Workspace operations end to end on temp dirs: two 'machines' share a tree file."""

import os
from pathlib import Path

import pytest

from arboretum import config, gitops, paths
from arboretum.config import Config, State
from arboretum.disk import DiskState
from arboretum.syncrules import Mode
from arboretum.tree import Tree
from arboretum.workspace import NeedsConfirmation, OpError, Workspace

from .conftest import git


def machine(tmp_path: Path, name: str, monkeypatch, trash) -> Workspace:
    """Point XDG dirs at a per-machine folder and load a fresh workspace."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / name / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / name / "state"))
    return Workspace(Config.load(), config.load_tree() or Tree(), State.load(), trash_fn=trash)


def build_existing_tree(root: Path, make_remote) -> dict:
    """A machine that already has a tree in use."""
    rems = {n: make_remote(n) for n in ("site", "app", "blog")}
    for rel, n in (("WEB/site", "site"), ("DESKTOP/app-local-name", "app"), ("WEB/MY/blog", "blog")):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        git("clone", "-q", rems[n].url, str(root / rel))
    (root / "TEST").mkdir()
    (root / "DESKTOP/notes-project").mkdir()
    (root / "DESKTOP/notes-project/todo.txt").write_text("x")
    (root / "PRIVATE").mkdir()
    (root / "PRIVATE/keys.txt").write_text("secret")
    return rems


def test_init_adopts_existing_tree(tmp_path, make_remote, monkeypatch, fake_trash):
    root = tmp_path / "A-root"
    build_existing_tree(root, make_remote)
    ws = machine(tmp_path, "A", monkeypatch, fake_trash)
    adoption, result, _ = ws.init(root, exclude=["PRIVATE"])
    assert sorted(ws.tree.entries) == ["DESKTOP/app-local-name", "WEB/MY/blog", "WEB/site"]
    assert "TEST" in ws.tree.all_folders()
    assert result.projects == ["DESKTOP/notes-project"]
    assert "PRIVATE" not in ws.tree.all_folders() and "PRIVATE" not in result.projects
    assert ws.tree.revision is not None


def test_export_import_reproduces_tree_with_placeholders(tmp_path, make_remote, monkeypatch, fake_trash):
    root_a = tmp_path / "A-root"
    build_existing_tree(root_a, make_remote)
    a = machine(tmp_path, "A", monkeypatch, fake_trash)
    a.init(root_a, exclude=["PRIVATE"])
    file = a.export(tmp_path / "carry" / "my-tree")
    assert file.name == "my-tree.arboretum"

    b = machine(tmp_path, "B", monkeypatch, fake_trash)
    root_b = tmp_path / "B-root"
    rep = b.import_(file, root=root_b)
    assert rep.first
    for rel in ("WEB/site", "WEB/MY/blog", "DESKTOP/app-local-name"):
        assert (root_b / rel).is_dir() and not any((root_b / rel).iterdir())
    assert (root_b / "TEST").is_dir()
    assert not (root_b / "DESKTOP/notes-project").exists()
    rows = {r.path: r.state for r in b.status()}
    assert set(rows.values()) == {DiskState.PLACEHOLDER}

    res = b.get(["WEB"])
    assert sorted(r.path for r in res) == ["WEB/MY/blog", "WEB/site"]
    assert all(r.outcome == "ok" for r in res)
    assert b.status("DESKTOP")[0].state == DiskState.PLACEHOLDER


def test_place_mkdir_and_levels(tmp_path, make_remote, monkeypatch, fake_trash):
    rem = make_remote("tool")
    ws = machine(tmp_path, "A", monkeypatch, fake_trash)
    ws.init(tmp_path / "root")
    ws.mkdir("PYTHON")
    e = ws.place(rem.url, "PYTHON")
    assert e.path == "PYTHON/tool"
    assert (tmp_path / "root/PYTHON/tool").is_dir()
    with pytest.raises(OpError):
        ws.place(rem.url, "")                  # already placed
    ws.set_level("PYTHON", "L2")
    assert (tmp_path / "root/PYTHON/tool").is_dir()
    assert ws.sync(auto=True) == []                 # not downloaded: the timer never clones (D54)
    ws.get(["PYTHON/tool"])
    rem.push_change("f.txt", "1")
    res = ws.sync(auto=True)
    assert [r.actions for r in res] == [["fast-forward"]]
    ws.set_level("PYTHON", "L0")
    assert ws.sync(auto=True) == []
    with pytest.raises(OpError):
        ws.set_level("PYTHON", "L9")


def test_sync_now_leaves_repos_not_downloaded_alone(tmp_path, make_remote, monkeypatch, fake_trash):
    # D48: "Sync Now" pulls and pushes what is on this computer; Getir downloads.
    here, away = make_remote("here"), make_remote("away")
    ws = machine(tmp_path, "A", monkeypatch, fake_trash)
    ws.init(tmp_path / "root")
    ws.place(here.url, "")
    ws.place(away.url, "")
    ws.get(["here"])
    res = ws.sync([])
    assert [r.path for r in res] == ["here"]
    assert not gitops.is_repo(tmp_path / "root/away")
    assert ws.sync(["away"]) == []


def test_move_renames_on_disk_and_in_tree(tmp_path, make_remote, monkeypatch, fake_trash):
    root = tmp_path / "root"
    build_existing_tree(root, make_remote)
    ws = machine(tmp_path, "A", monkeypatch, fake_trash)
    ws.init(root, exclude=["PRIVATE"])
    ws.set_level("WEB/MY", "L2")
    ws.move("WEB/MY", "SITES")
    assert "SITES/blog" in ws.tree.entries and gitops.is_repo(root / "SITES/blog")
    assert ws.cfg.levels == {"SITES": {"level": "L2"}}
    ws.move("WEB/site", "SITES")              # into an existing folder
    assert "SITES/site" in ws.tree.entries


def test_remove_this_machine_vs_tree(tmp_path, make_remote, monkeypatch, fake_trash):
    root = tmp_path / "root"
    build_existing_tree(root, make_remote)
    ws = machine(tmp_path, "A", monkeypatch, fake_trash)
    ws.init(root, exclude=["PRIVATE"])
    (root / "WEB/site/wip.txt").write_text("unsaved")
    with pytest.raises(NeedsConfirmation) as info:
        ws.remove("WEB/site")
    assert any("uncommitted" in w for w in info.value.warnings)
    ws.remove("WEB/site", force=True)
    assert (root / "WEB/site").is_dir() and not any((root / "WEB/site").iterdir())
    assert "WEB/site" in ws.tree.entries
    ws.remove("DESKTOP/app-local-name", from_tree=True)
    assert "DESKTOP/app-local-name" not in ws.tree.entries
    assert "DESKTOP" in ws.tree.all_folders() or (root / "DESKTOP").is_dir()
    assert len(fake_trash.trashed) == 2


def test_changes_flow_to_other_machine(tmp_path, make_remote, monkeypatch, fake_trash):
    root_a, root_b = tmp_path / "A-root", tmp_path / "B-root"
    build_existing_tree(root_a, make_remote)
    a = machine(tmp_path, "A", monkeypatch, fake_trash)
    a.init(root_a, exclude=["PRIVATE"])
    f = a.export(tmp_path / "t.arboretum")
    b = machine(tmp_path, "B", monkeypatch, fake_trash)
    b.import_(f, root=root_b)
    b.get(["WEB/site", "WEB/MY/blog"])
    (root_b / "WEB/MY/blog/draft.md").write_text("unsaved")

    a = machine(tmp_path, "A", monkeypatch, fake_trash)
    a.move("WEB/site", "SITES/site")
    a.move("WEB/MY/blog", "SITES/blog")
    a.remove("DESKTOP/app-local-name", from_tree=True)
    a.mkdir("PYTHON")
    a.export(f)

    b = machine(tmp_path, "B", monkeypatch, fake_trash)
    rep = b.import_(f)
    assert ("WEB/site", "SITES/site") in rep.disk.moved
    assert gitops.is_repo(root_b / "SITES/site")
    assert ("WEB/MY/blog", "SITES/blog") in rep.disk.needs_confirmation
    assert gitops.is_repo(root_b / "WEB/MY/blog")              # dirty: not moved
    assert not (root_b / "DESKTOP/app-local-name").exists()     # placeholder removed
    assert (root_b / "PYTHON").is_dir()
    b.relocate("WEB/MY/blog", "SITES/blog", force=True)
    assert (root_b / "SITES/blog/draft.md").read_text() == "unsaved"


def test_fetched_repo_removed_elsewhere_becomes_orphan(tmp_path, make_remote, monkeypatch, fake_trash):
    root_a, root_b = tmp_path / "A-root", tmp_path / "B-root"
    build_existing_tree(root_a, make_remote)
    a = machine(tmp_path, "A", monkeypatch, fake_trash)
    a.init(root_a, exclude=["PRIVATE"])
    f = a.export(tmp_path / "t.arboretum")
    b = machine(tmp_path, "B", monkeypatch, fake_trash)
    b.import_(f, root=root_b)
    b.get(["WEB/site"])
    a = machine(tmp_path, "A", monkeypatch, fake_trash)
    a.remove("WEB/site", from_tree=True, force=True)
    a.export(f)
    b = machine(tmp_path, "B", monkeypatch, fake_trash)
    rep = b.import_(f)
    assert rep.disk.orphaned == ["WEB/site"]
    assert gitops.is_repo(root_b / "WEB/site")
    adoption, _ = b.scan()
    assert "WEB/site" not in adoption.added                      # orphans are not re-adopted


def test_import_finds_repo_already_elsewhere(tmp_path, make_remote, monkeypatch, fake_trash):
    root_a, root_b = tmp_path / "A-root", tmp_path / "B-root"
    rems = build_existing_tree(root_a, make_remote)
    a = machine(tmp_path, "A", monkeypatch, fake_trash)
    a.init(root_a, exclude=["PRIVATE"])
    f = a.export(tmp_path / "t.arboretum")
    (root_b / "old-place").mkdir(parents=True)
    git("clone", "-q", rems["site"].url, str(root_b / "old-place/site"))
    b = machine(tmp_path, "B", monkeypatch, fake_trash)
    rep = b.import_(f, root=root_b)
    assert rep.duplicates == [("old-place/site", "WEB/site")]
    b.relocate("old-place/site", "WEB/site")
    assert b.status("WEB/site")[0].state == DiskState.FETCHED


def test_off_limits_paths_are_refused(tmp_path, monkeypatch, fake_trash):
    ws = machine(tmp_path, "A", monkeypatch, fake_trash)
    ws.init(tmp_path / "root", exclude=["PRIVATE"])
    with pytest.raises(OpError):
        ws.mkdir("PRIVATE/x")
    with pytest.raises(OpError):
        ws.tree_path(os.path.abspath("/etc"))


def test_change_root_carrying_the_tree(tmp_path, make_remote, monkeypatch, fake_trash):
    old = tmp_path / "A-root"
    rems = build_existing_tree(old, make_remote)
    ws = machine(tmp_path, "A", monkeypatch, fake_trash)
    ws.init(old, exclude=["PRIVATE"])
    ws.set_level("WEB", "L2")
    before = set(ws.tree.entries)
    new = tmp_path / "B-root"
    git("clone", "-q", rems["blog"].url, str(new / "WEB/MY/blog"))   # already there
    (new / "OTHER").mkdir()
    ws.change_root_carry(new, exclude=["OTHER"])
    assert ws.cfg.root == str(new) and ws.cfg.exclude == ["OTHER"]
    assert set(ws.tree.entries) == before                    # same tree
    assert ws.cfg.levels == {"WEB": {"level": "L2"}}        # levels follow the paths
    assert ws.status("WEB/MY/blog")[0].state == DiskState.FETCHED
    assert ws.status("WEB/site")[0].state == DiskState.PLACEHOLDER
    assert (old / "WEB/site/.git").is_dir() and (old / "PRIVATE/keys.txt").exists()  # old root untouched
    assert len(list((tmp_path / "A/state/arboretum/backups").iterdir())) == 1
    again = Workspace(Config.load(), config.load_tree(), State.load(), trash_fn=fake_trash)
    assert again.cfg.root == str(new) and set(again.tree.entries) == before


def test_change_root_starting_over(tmp_path, make_remote, monkeypatch, fake_trash):
    old = tmp_path / "A-root"
    rems = build_existing_tree(old, make_remote)
    ws = machine(tmp_path, "A", monkeypatch, fake_trash)
    ws.init(old, exclude=["PRIVATE"])
    ws.set_level("WEB", "L2")
    new = tmp_path / "B-root"
    git("clone", "-q", rems["app"].url, str(new / "CODE/app"))
    ws.change_root_fresh(new)
    assert ws.cfg.root == str(new) and ws.cfg.levels == {}
    assert set(ws.tree.entries) == {"CODE/app"}
    assert (old / "WEB/site/.git").is_dir()                  # old root untouched
    backups = list((tmp_path / "A/state/arboretum/backups").iterdir())
    assert len(backups) == 1 and "WEB/site" in Tree.loads(backups[0].read_text()).entries


def test_change_root_refusals_keep_the_old_root(tmp_path, make_remote, monkeypatch, fake_trash):
    old = tmp_path / "A-root"
    build_existing_tree(old, make_remote)
    ws = machine(tmp_path, "A", monkeypatch, fake_trash)
    ws.init(old, exclude=["PRIVATE"])
    entries = set(ws.tree.entries)
    with pytest.raises(OpError):
        ws.change_root_carry(old)                            # same folder
    with pytest.raises(OpError):
        ws.change_root_fresh(tmp_path / "B-root", exclude=["../x"])
    assert ws.cfg.root == str(old) and ws.cfg.exclude == ["PRIVATE"]
    assert set(ws.tree.entries) == entries


def test_empty_tree_folder_that_became_a_clone_is_adopted(tmp_path, make_remote, monkeypatch, fake_trash):
    root = tmp_path / "A-root"
    rems = build_existing_tree(root, make_remote)
    ws = machine(tmp_path, "A", monkeypatch, fake_trash)
    ws.init(root, exclude=["PRIVATE"])
    assert "TEST" in ws.tree.folders and "TEST" not in ws.tree.entries
    vault = make_remote("vault")
    git("init", "-q", str(root / "TEST"))                 # the user links the folder by hand
    git("remote", "add", "origin", vault.url, cwd=root / "TEST")
    adoption, _ = ws.scan()
    assert adoption.added == ["TEST"]
    assert "TEST" in ws.tree.entries and "TEST" not in ws.tree.folders
    # A folder that holds tree items stays a folder: a repo cannot contain entries.
    git("init", "-q", str(root / "WEB"))
    git("remote", "add", "origin", rems["site"].url + "-other", cwd=root / "WEB")
    adoption, _ = ws.scan()
    assert "WEB" not in ws.tree.entries and "WEB/site" in ws.tree.entries


def test_tree_folder_with_subfolders_that_became_a_clone_is_adopted(
        tmp_path, make_remote, monkeypatch, fake_trash):
    # Keep this distinct from WEB/site even on case-insensitive file systems.
    # The user made VAULT/Docs and VAULT/Project in the app, filled them, then
    # turned VAULT into a repo and pushed it: VAULT is that repo now.
    root_a, root_b = tmp_path / "A-root", tmp_path / "B-root"
    build_existing_tree(root_a, make_remote)
    a = machine(tmp_path, "A", monkeypatch, fake_trash)
    a.init(root_a, exclude=["PRIVATE"])
    a.mkdir("WEB/VAULT/Docs")
    a.mkdir("WEB/VAULT/Project")
    a.save()
    b = machine(tmp_path, "B", monkeypatch, fake_trash)
    b.import_(a.export(tmp_path / "t1.arboretum"), root=root_b)
    assert (root_b / "WEB/VAULT/Docs").is_dir()

    a = machine(tmp_path, "A", monkeypatch, fake_trash)
    folder = root_a / "WEB/VAULT"
    (folder / "Docs/readme.txt").write_text("x")
    vault = make_remote("vault")
    git("init", "-q", str(folder))
    git("remote", "add", "origin", vault.url, cwd=folder)
    adoption, _ = a.scan()
    assert adoption.added == ["WEB/VAULT"] and not adoption.conflicts
    assert a.tree.entries["WEB/VAULT"].remote == vault.url
    assert not any(paths.is_within(f, "WEB/VAULT") for f in a.tree.folders)

    # The other machine's empty category folders give way to the placeholder.
    f = a.export(tmp_path / "t2.arboretum")
    b = machine(tmp_path, "B", monkeypatch, fake_trash)
    b.import_(f)
    assert b.status("WEB/VAULT")[0].state == DiskState.PLACEHOLDER
    assert not (root_b / "WEB/VAULT/Docs").exists()


def test_multi_repo_run_reports_how_many_are_finished(tmp_path, make_remote, monkeypatch, fake_trash):
    from arboretum import progress
    root_a, root_b = tmp_path / "A-root", tmp_path / "B-root"
    build_existing_tree(root_a, make_remote)
    a = machine(tmp_path, "A", monkeypatch, fake_trash)
    a.init(root_a, exclude=["PRIVATE"])
    b = machine(tmp_path, "B", monkeypatch, fake_trash)
    b.import_(a.export(tmp_path / "t.arboretum"), root=root_b)
    events = []
    res = b.get(["WEB"], report=events.append)
    assert len(res) == 2
    starts = [p for p in events if p.step == progress.START]
    ends = [p for p in events if p.step == progress.FINISHED]
    assert sorted(p.path for p in starts) == ["WEB/MY/blog", "WEB/site"]
    assert sorted(p.done for p in ends) == [1, 2] and all(p.total == 2 for p in events)
    assert any(p.step == progress.CLONE for p in events)


def test_sync_now_runs_the_chosen_mode_whatever_the_setting(tmp_path, make_remote, monkeypatch, fake_trash):
    # D54: the folder's automatic setting does not shape Sync Now.
    rem = make_remote("tool")
    ws = machine(tmp_path, "A", monkeypatch, fake_trash)
    ws.init(tmp_path / "root")
    ws.place(rem.url, "")
    ws.get(["tool"])
    ws.set_level("", "L3")                          # automatic commit and sync
    (tmp_path / "root/tool/new.txt").write_text("n")
    res = ws.sync(["tool"])                         # default: pull and push, no commit
    assert res[0].actions == [] and gitops.status(tmp_path / "root/tool").untracked == 1
    res = ws.sync(["tool"], mode=Mode.COMMIT, message="by hand")
    assert res[0].actions == ["commit", "push"]
    assert git("log", "-1", "--format=%s", cwd=rem.bare) == "by hand"


def test_check_fetches_downloaded_repos_and_statuses_tell_what_waits(tmp_path, make_remote, monkeypatch,
                                                                     fake_trash):
    a, b, c = make_remote("a"), make_remote("b"), make_remote("c")
    ws = machine(tmp_path, "A", monkeypatch, fake_trash)
    ws.init(tmp_path / "root")
    for rem in (a, b, c):
        ws.place(rem.url, "WEB")
    ws.get(["WEB/a", "WEB/b"])                       # c stays a placeholder
    ws.set_level("WEB/b", "L2")
    a.push_change("x", "1")
    b.push_change("y", "1")
    res = ws.check(skip_auto=True)                   # b is left to the timer's sync
    assert [r.path for r in res] == ["WEB/a"] and ws.state.last_check
    statuses = ws.repo_statuses("WEB")
    assert set(statuses) == {"WEB/a", "WEB/b"}
    assert (statuses["WEB/a"].behind, statuses["WEB/b"].behind) == (1, 0)
    assert {r.path for r in ws.check()} == {"WEB/a", "WEB/b"}
    assert ws.repo_statuses("WEB")["WEB/b"].behind == 1

    # D95: the remote answered, so an earlier "could not reach it" is over;
    # other trouble is not the check's to settle.
    ws.state.last_sync["WEB/a"] = {"outcome": "error", "message": "fetch failed: no network"}
    ws.state.last_sync["WEB/b"] = {"outcome": "attention", "message": "unresolved conflicts"}
    ws.check()
    assert "WEB/a" not in ws.state.last_sync and "WEB/b" in ws.state.last_sync

    # D65: a sync that reached every downloaded repo counts as a check; one
    # that reached only some does not.
    ws.state.last_check = None
    ws.sync(["WEB/a"])
    assert ws.state.last_check is None
    ws.sync([""], mode=Mode.PULL)
    assert ws.state.last_check


def test_intervals_are_set_checked_and_kept(tmp_path, monkeypatch, fake_trash):
    # D63: two schedules, 15 minutes each by default.
    ws = machine(tmp_path, "A", monkeypatch, fake_trash)
    assert (ws.cfg.check_interval_minutes, ws.cfg.sync_interval_minutes) == (15, 15)
    ws.set_intervals(check=5, sync=60)
    assert (Config.load().check_interval_minutes, Config.load().sync_interval_minutes) == (5, 60)
    for bad in (0, -3, 24 * 60 + 1):
        with pytest.raises(OpError):
            ws.set_intervals(check=bad)
    raw = (config.config_dir() / "config.json")
    raw.write_text(raw.read_text().replace('"check_interval_minutes": 5', '"check_interval_minutes": "x"'))
    assert Config.load().check_interval_minutes == 15        # unusable value: the default


def test_favorites_follow_moves_and_travel(tmp_path, make_remote, monkeypatch, fake_trash):
    root = tmp_path / "root"
    build_existing_tree(root, make_remote)
    a = machine(tmp_path, "A", monkeypatch, fake_trash)
    a.init(root, exclude=["PRIVATE"])
    (root / "DESKTOP/notes").mkdir()
    for p in ("WEB/MY/blog", "DESKTOP/notes", "TEST"):
        a.set_favorite(p, True)
    with pytest.raises(OpError):
        a.set_favorite("PRIVATE", True)                # off-limits
    with pytest.raises(OpError):
        a.set_favorite("", True)
    a.move("WEB/MY", "SITES")                          # tree folder
    a.move("DESKTOP/notes", "DESKTOP/notes2")          # plain folder
    assert a.tree.favorites == ["SITES/blog", "DESKTOP/notes2", "TEST"]
    a.move_favorite("TEST", 0)

    file = a.export(tmp_path / "carry/t")
    b = machine(tmp_path, "B", monkeypatch, fake_trash)
    b.import_(file, root=tmp_path / "B-root")
    assert [(f.path, f.present) for f in b.favorites()] == [
        ("TEST", True), ("SITES/blog", True), ("DESKTOP/notes2", False)]

    # Starred on B, unstarred on A: both carried by the next import.
    b.set_favorite("SITES", True)
    file2 = b.export(tmp_path / "carry/t2")     # before the XDG dirs switch back to A
    a2 = machine(tmp_path, "A", monkeypatch, fake_trash)
    a2.set_favorite("TEST", False)
    a2.import_(file2)
    assert a2.tree.favorites == ["SITES/blog", "DESKTOP/notes2", "SITES"]


def test_deleting_a_folder_drops_its_star(tmp_path, make_remote, monkeypatch, fake_trash):
    root = tmp_path / "root"
    build_existing_tree(root, make_remote)
    ws = machine(tmp_path, "A", monkeypatch, fake_trash)
    ws.init(root, exclude=["PRIVATE"])
    for p in ("DESKTOP/notes-project", "WEB/site", "TEST"):
        ws.set_favorite(p, True)
    ws.remove("WEB/site")                       # only this computer: star stays
    assert "WEB/site" in ws.tree.favorites
    ws.remove("DESKTOP/notes-project", force=True)      # plain folder to the trash
    ws.remove("TEST", from_tree=True)
    assert ws.tree.favorites == ["WEB/site"]
