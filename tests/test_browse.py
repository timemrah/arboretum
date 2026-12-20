import os

import pytest

from arboretum import browse
from arboretum.browse import Kind
from arboretum.config import Config, State
from arboretum.disk import DiskState
from arboretum.tree import Tree
from arboretum.workspace import OpError, Workspace
from tests.conftest import git


def make_ws(tmp_path, make_remote):
    root = tmp_path / "root"
    rem = make_remote("lib")
    ws = Workspace(Config(root=str(root), exclude=["SECRET"]), Tree(), State())
    ws.init(root)
    ws.mkdir("WEB")
    ws.place(rem.url, "WEB", name="lib")
    ws.place("https://github.com/o/site.git", "WEB")
    ws.get(["WEB/lib"])
    (root / "WEB/notes.txt").write_text("x")
    (root / "WEB/.hidden").mkdir()
    (root / "WEB/project").mkdir()
    (root / "WEB/project/main.py").write_text("print()")
    (root / "WEB/loose").mkdir()
    git("init", "-q", str(root / "WEB/loose"))
    (root / "SECRET").mkdir()
    os.symlink(tmp_path, root / "WEB/link")
    return ws, root


def test_folder_listing_merges_disk_and_tree(tmp_path, make_remote):
    ws, root = make_ws(tmp_path, make_remote)
    assert [i.name for i in browse.list_folder(ws, "")] == ["WEB"]     # SECRET never listed
    items = {i.name: i for i in browse.list_folder(ws, "WEB")}
    assert set(items) == {"lib", "site", "notes.txt", "project", "loose", "link"}
    assert (items["lib"].kind, items["lib"].state) == (Kind.REPO, DiskState.FETCHED)
    assert (items["site"].kind, items["site"].state) == (Kind.REPO, DiskState.PLACEHOLDER)
    assert items["lib"].last["outcome"] == "ok"
    assert items["project"].kind == Kind.PROJECT and items["loose"].kind == Kind.LOOSE_REPO
    assert items["notes.txt"].kind == Kind.FILE and items["link"].kind == Kind.LINK
    names = [i.name for i in browse.list_folder(ws, "WEB")]
    assert names.index("site") < names.index("link") and names[-2:] == ["link", "notes.txt"]
    assert names[:2] == ["lib", "loose"]                    # repos on this computer first (D52)
    assert [browse.downloaded(items[n]) for n in ("lib", "loose", "site", "project")] == [
        True, True, False, False]


def test_missing_tree_items_are_listed(tmp_path, make_remote):
    ws, root = make_ws(tmp_path, make_remote)
    os.rmdir(root / "WEB/site")
    site = {i.name: i for i in browse.list_folder(ws, "WEB")}["site"]
    assert site.state == DiskState.MISSING and not site.enterable


def test_inside_a_repo_everything_is_plain(tmp_path, make_remote):
    ws, root = make_ws(tmp_path, make_remote)
    (root / "WEB/lib/src").mkdir()
    items = {i.name: i.kind for i in browse.list_folder(ws, "WEB/lib")}
    assert items == {"README": Kind.FILE, "src": Kind.DIR}
    assert browse.inside_repo(ws, "WEB/lib/src") and not browse.inside_repo(ws, "WEB")


def test_mkdir_inside_repo_is_a_plain_folder(tmp_path, make_remote):
    ws, root = make_ws(tmp_path, make_remote)
    ws.mkdir("WEB/lib/docs")
    assert (root / "WEB/lib/docs").is_dir() and "WEB/lib/docs" not in ws.tree.all_folders()
    with pytest.raises(OpError, match="before"):
        ws.mkdir("WEB/site/docs")


def test_place_target_is_the_selected_folder_else_the_open_one(tmp_path, make_remote):
    ws, _root = make_ws(tmp_path, make_remote)
    web = {i.name: i for i in browse.list_folder(ws, "WEB")}
    top = {i.name: i for i in browse.list_folder(ws, "")}
    assert browse.place_target("WEB", None) == "WEB"
    assert browse.place_target("", top["WEB"]) == "WEB"                 # tree folder
    assert browse.place_target("WEB", web["project"]) == "WEB/project"  # plain folder with files
    for name in ("lib", "site", "notes.txt", "link", "loose"):          # not places for repos
        assert browse.place_target("WEB", web[name]) == "WEB"


def test_terminal_follows_the_selected_folder_else_the_one_on_screen(tmp_path, make_remote):
    ws, root = make_ws(tmp_path, make_remote)
    (root / "WEB/lib/src").mkdir()
    web = {i.name: i for i in browse.list_folder(ws, "WEB")}
    inner = {i.name: i for i in browse.list_folder(ws, "WEB/lib")}
    target = lambda cwd, sel: browse.terminal_target(cwd, sel, ws.tree.entry_containing)  # noqa: E731
    # D53: any folder selected, downloaded or not, repo or not.
    for name in ("lib", "site", "loose", "project"):
        assert target("WEB", web[name]) == "WEB/" + name
    assert target("WEB/lib", inner["src"]) == "WEB/lib/src"
    for name in ("notes.txt", "link"):                       # not folders: panel stays
        assert target("WEB", web[name]) is None
    assert target("WEB", None) == "WEB" and target("", None) == ""
    assert target("WEB/lib/src", None) == "WEB/lib"          # inside a repo: the repo
    os.rmdir(root / "WEB/site")
    missing = {i.name: i for i in browse.list_folder(ws, "WEB")}["site"]
    assert target("WEB", missing) is None


def test_a_terminal_tab_selects_its_folder_in_the_parent(tmp_path, make_remote):
    ws, root = make_ws(tmp_path, make_remote)
    (root / "WEB/lib/src").mkdir()
    target = lambda cwd, sel: browse.terminal_target(cwd, sel, ws.tree.entry_containing)  # noqa: E731
    # D86: the inverse of terminal_target, so the panel stays on the tab.
    for path in ("WEB/lib", "WEB/lib/src", "WEB"):
        cwd, sel = browse.reveal_target(path)
        items = {i.path: i for i in browse.list_folder(ws, cwd)}
        assert target(cwd, items[sel]) == path
    assert browse.reveal_target("") == ("", None) and target("", None) == ""


def test_git_folder_tells_repos_from_plain_folders(tmp_path, make_remote):
    ws, root = make_ws(tmp_path, make_remote)
    (root / "WEB/lib/src").mkdir()
    assert browse.git_folder(root, "WEB/lib") and browse.git_folder(root, "WEB/lib/src")
    assert browse.git_folder(root, "WEB/loose")
    for rel in ("WEB/site", "WEB/project", "WEB", ""):       # not downloaded, plain, root
        assert not browse.git_folder(root, rel)
    assert not browse.git_folder(root, "WEB/link")           # symlink: refused
    assert browse.git_top(root, "WEB/lib/src") == "WEB/lib"
    assert browse.git_top(root, "WEB/lib") == "WEB/lib"
