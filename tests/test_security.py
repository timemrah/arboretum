"""Nothing may leave the root: not through symlinks, not through a crafted
tree file, not through a suggested root."""

import os
import sys

import pytest

from arboretum import disk, engine
from arboretum.config import Config, State
from arboretum.tree import Tree, TreeError, diff
from arboretum.workspace import OpError, Workspace, check_root


def test_symlinked_ancestor_is_never_followed(tmp_path):
    root, outside = tmp_path / "root", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    os.symlink(outside, root / "WEB")
    t = Tree()
    t.place("WEB/site", "https://github.com/o/site.git")
    t.add_folder("WEB/deeper/x")
    rep = disk.ensure_tree(root, t)
    assert rep.problems and not any(outside.iterdir())
    assert disk.probe(root, t.entries["WEB/site"]) == disk.DiskState.UNSAFE
    r = engine.get(root, t.entries["WEB/site"])
    assert r.outcome != "ok" and not any(outside.iterdir())


def test_tree_file_cannot_nest_repo_inside_repo():
    with pytest.raises(TreeError):
        Tree.loads('{"format": "arboretum-tree", "version": 1, "entries": ['
                   '{"path": "A", "remote": "r1"}, {"path": "A/link/x", "remote": "r2"}]}')


@pytest.mark.parametrize("p", [".ssh/x", "WEB/.config", ".git"])
def test_hidden_components_rejected(p):
    with pytest.raises(TreeError):
        Tree.loads('{"format": "arboretum-tree", "version": 1, "entries": '
                   f'[{{"path": "{p}", "remote": "r"}}]}}')


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX folders; Windows in test_system.py")
def test_root_must_be_a_projects_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    for bad in ("/", "~", "/etc", "/usr/local/x"):
        with pytest.raises(OpError):
            check_root(bad)
    assert check_root("~/PROJECTS") == tmp_path / "home" / "PROJECTS"


def test_import_never_picks_root_from_file(tmp_path, fake_trash):
    f = tmp_path / "t.arboretum"
    t = Tree(root_hint="~/x")
    t.place("a", "https://github.com/o/a.git")
    f.write_text(t.dumps())
    ws = Workspace(Config(), Tree(), State(), trash_fn=fake_trash)
    with pytest.raises(OpError, match="suggests ~/x"):
        ws.import_(f)


def test_remove_through_symlink_is_refused(tmp_path, fake_trash):
    root, outside = tmp_path / "root", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (outside / "precious.txt").write_text("keep")
    os.symlink(outside, root / "link")
    ws = Workspace(Config(root=str(root)), Tree(), State(), trash_fn=fake_trash)
    with pytest.raises(OpError):
        ws.remove("link/precious.txt")
    assert (outside / "precious.txt").exists() and not fake_trash.trashed
    ws.remove("link")                     # the link itself may go to the trash
    assert fake_trash.trashed == [root / "link"] and (outside / "precious.txt").exists()


def test_entry_moves_refuse_symlink_targets(tmp_path):
    root, outside = tmp_path / "root", tmp_path / "outside"
    (root / "A").mkdir(parents=True)
    outside.mkdir()
    os.symlink(outside, root / "B")
    old, new = Tree(), Tree()
    old.place("A/p", "https://github.com/o/p.git")
    new.place("B/p", "https://github.com/o/p.git")
    (root / "A/p").mkdir()
    rep = disk.apply_changes(root, diff(old, new), new)
    assert rep.problems and not any(outside.iterdir())
