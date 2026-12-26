"""GUI helpers that need no display."""

import pytest

from arboretum.config import Config, State
from arboretum.syncrules import RepoStatus
from arboretum.tree import Tree
from arboretum.workspace import OpError, Workspace

labels = pytest.importorskip("arboretum.gui.labels")


def test_repo_detail_words():
    st = RepoStatus(branch="main", upstream="origin/main", ahead=2, behind=0, changed=1,
                    untracked=0, conflicted=0, in_progress=None, initial=False)
    assert labels.repo_detail(st) == "main · 2 commits to push · 1 change"
    clean = RepoStatus(branch="main", upstream="origin/main", ahead=0, behind=0, changed=0,
                       untracked=0, conflicted=0, in_progress=None, initial=False)
    assert labels.repo_detail(clean) == "main · up to date"
    assert labels.repo_detail(st, counts=False) == "main"         # the row shows the counts (D60)
    assert labels.repo_detail(clean, counts=False) == "main · up to date"


def test_every_sync_mode_has_an_icon():
    from pathlib import Path
    shipped = {p.stem for p in (Path(labels.__file__).parent / "icons").rglob("*.svg")}
    icons = [labels.mode_icon(m) for m in labels.MODES]
    assert len(set(icons)) == len(labels.MODES)
    assert all(i in shipped for i in icons if i.startswith("arboretum-"))


def test_valid_names():
    dialogs = pytest.importorskip("arboretum.gui.dialogs")
    assert dialogs.valid_name("WEB")
    assert not any(dialogs.valid_name(n) for n in ("", ".hidden", "a/b"))


def test_excluded_folders_are_validated():
    ws = Workspace(Config(), Tree(), State())
    ws.add_excluded(["SECRET", "SECRET/", "A/B"])
    assert ws.cfg.exclude == ["SECRET", "A/B"]
    with pytest.raises(OpError):
        ws.add_excluded(["../x"])


def test_progress_text():
    from arboretum import progress
    from arboretum.progress import Progress
    one = Progress(progress.CLONE, "WEB/site", total=1, phase="Receiving objects", percent=45,
                   detail="12.34 MiB | 5.00 MiB/s")
    assert labels.progress_text(one) == ("WEB/site · downloading · receiving · 12.34 MiB | 5.00 MiB/s", 0.45)
    many = Progress(progress.START, "WEB/blog", done=3, total=12)
    assert labels.progress_text(many) == ("3 of 12 finished · WEB/blog", 0.25)
    quiet = labels.progress_text(one, title="Downloading")[0]
    assert quiet == "WEB/site · receiving · 12.34 MiB | 5.00 MiB/s"
    counting = Progress(progress.COUNT, "SECRETS", detail="1500")
    assert labels.progress_text(counting) == ("SECRETS · counting files · 1500 files", None)
    assert labels.progress_text(Progress(progress.CREATE, "notes"))[1] is None


def test_display_path_before_first_root():
    # The window is built before the first-run dialog picks a root; this used
    # to raise and the app never opened on a fresh machine.
    window = pytest.importorskip("arboretum.gui.window")
    from types import SimpleNamespace

    fake = SimpleNamespace(ws=Workspace(Config(), Tree(), State()))
    assert window.MainWindow.display_path(fake, "") == ""
    assert window.MainWindow.display_path(fake, "WEB/site") == "WEB › site"
    fake.ws.cfg.root = "/home/u/PROJECTS"
    assert window.MainWindow.display_path(fake, "WEB") == "PROJECTS › WEB"


def test_sync_setting_choices(tmp_path):
    # D58: the root lists Off / On / On (commit); below it Default comes first.
    dialogs = pytest.importorskip("arboretum.gui.dialogs")
    ws = Workspace(Config(root=str(tmp_path)), Tree(), State())
    ws.tree.add_folder("WEB")
    root = dialogs.level_choices(ws, "")
    assert root.levels == ["Off", "On", "On (commit)"] and not root.inherit and root.level == 0
    assert dialogs.chosen_setting(root, 0) is None              # Off at the root: no setting kept
    assert dialogs.chosen_setting(root, 2) == "L3"
    ws.cfg.levels = {"": {"level": "L2"}}
    web = dialogs.level_choices(ws, "WEB")
    assert web.levels == ["Default", "Off", "On", "On (commit)"] and web.level == 0
    assert web.hint == "parent folder: On"
    assert dialogs.chosen_setting(web, 0) is None and dialogs.chosen_setting(web, 1) == "L0"
    ws.cfg.levels["WEB"] = {"level": "L0"}
    assert dialogs.level_choices(ws, "WEB").level == 1


def test_repos_and_folders_look_different():
    # D59: the repo mark for repos, green on disk, yellow not downloaded.
    from arboretum.browse import Item, Kind
    from arboretum.disk import DiskState
    on = Item("a", "a", Kind.REPO, state=DiskState.FETCHED)
    off = Item("b", "b", Kind.REPO, state=DiskState.PLACEHOLDER)
    loose = Item("c", "c", Kind.LOOSE_REPO)
    plain = Item("d", "d", Kind.FOLDER)
    assert labels.icon(on) == labels.icon(off) == labels.icon(loose) == labels.REPO_ICON
    assert labels.icon(plain) == "folder-symbolic"
    assert labels.icon_style(on) == ["repo-mark", "clean"]
    assert labels.icon_style(off) == ["repo-mark", "absent"]
    assert labels.icon_style(loose) == labels.icon_style(plain) == []


def test_repo_mark_colours_and_badges():
    # D61: red not downloaded, yellow changes, blue unpushed, green done.
    def st(**kw):
        base = dict(branch="main", upstream="origin/main", ahead=0, behind=0, changed=0, untracked=0,
                    conflicted=0, in_progress=None, initial=False)
        return RepoStatus(**{**base, **kw})
    assert labels.repo_mark(False, None)[0] == "absent"
    assert labels.repo_mark(True, st())[0] == "clean"
    assert labels.repo_mark(True, st(untracked=1, ahead=2))[0] == "dirty"   # a commit comes first
    assert labels.repo_mark(True, st(ahead=2))[0] == "ahead"
    assert labels.repo_mark(True, st(behind=3))[0] == "clean"              # the remote's commits: a badge
    assert [t for _k, t, _tip in labels.status_badges(st())] == ["main", "up to date"]
    kinds = [(k, t) for k, t, _tip in labels.status_badges(st(behind=2, ahead=1, changed=1, untracked=2))]
    assert kinds == [("neutral", "main"), ("incoming", "Remote +2"), ("outgoing", "↑ 1 not pushed"),
                     ("changed", "✎ 3 changes")]


def test_overview_in_the_header():
    # D65: every downloaded repo at a glance, in a single repo's colours.
    from datetime import UTC, datetime

    from arboretum.syncrules import overview

    def st(**kw):
        base = dict(branch="main", upstream="origin/main")
        return RepoStatus(**{**base, **kw})
    clean = overview({"a": st(), "b": st()})
    assert labels.overview_mark(clean)[1] == ["repo-mark", "clean"]
    assert [t for _k, t, _tip in labels.overview_badges(clean)] == ["All in sync"]
    assert labels.overview_heading(clean) == "All 2 downloaded repos in sync"
    assert labels.overview_groups(clean) == []
    # The remote's commits leave the mark green, as on a repo row.
    assert labels.overview_mark(overview({"a": st(behind=1)}))[1] == ["repo-mark", "clean"]
    busy = overview({"a": st(behind=1), "b": st(ahead=1), "c": st(untracked=1), "d": st()})
    assert labels.overview_mark(busy)[1] == ["repo-mark", "dirty"]
    assert [t for _k, t, _tip in labels.overview_badges(busy)] == ["Remote: 1 repo", "↑ 1 repo", "✎ 1 repo"]
    assert labels.overview_heading(busy) == "3 of 4 downloaded repos wait"
    assert [k for k, _t, _r in labels.overview_groups(busy)] == ["changed", "outgoing", "incoming"]
    broken = overview({"a": st(conflicted=1)})
    assert labels.overview_mark(broken)[0] == "dialog-warning-symbolic"
    assert labels.overview_badges(broken)[0][:2] == ("problem", "⚠ 1 repo")

    now = datetime(2026, 12, 8, 15, 0).astimezone()
    today = now.replace(hour=14, minute=32).astimezone(UTC).isoformat()
    assert labels.checked_text(today, now) == "Remotes checked at 14:32"
    assert labels.checked_text("2026-12-01T10:00:00+00:00", now).startswith("Remotes checked on 01.12.2026")
    assert labels.checked_text(None) == labels.checked_text("garbage") == "Remotes not checked yet"


def test_a_branch_not_pushed_yet_is_calm():
    # D94: every new branch starts like this; blue, never the red of trouble.
    from arboretum import engine
    from arboretum.syncrules import NO_UPSTREAM, overview
    st = RepoStatus(branch="idea", upstream=None)
    assert [(k, t) for k, t, _tip in labels.status_badges(st)] == \
        [("neutral", "idea"), ("outgoing", "not on GitHub yet")]
    assert labels.repo_mark(True, st) == ("ahead", "Branch not on GitHub yet")
    ov = overview({"a": st})
    assert not ov.in_sync and ov.problems == []             # the work is only on this computer
    assert labels.overview_mark(ov)[1] == ["repo-mark", "ahead"]
    assert [(k, t) for k, t, _tip in labels.overview_badges(ov)] == [("outgoing", "New branch: 1 repo")]
    assert labels.overview_groups(ov) == [("outgoing", "Branch not on GitHub yet", ["a"])]
    assert not engine.needs_look(engine.ATTENTION, NO_UPSTREAM)
    assert engine.needs_look(engine.ATTENTION, "unresolved conflicts")
    assert engine.needs_look(engine.ERROR, "fetch: no network")
    assert not engine.needs_look(engine.OK, "up to date")
    assert "not on GitHub yet" in labels.result_text(NO_UPSTREAM)
    assert labels.result_text("other") == "other"
    detached = RepoStatus(branch=None, upstream=None)
    assert [t for _k, t, _tip in labels.status_badges(detached)] == ["detached"]


def test_dropped_files_are_typed_as_quoted_paths():
    # D68: as GNOME Terminal does, so a program in the shell sees the paths.
    terminal = pytest.importorskip("arboretum.gui.terminal")
    assert terminal.drop_text(["/home/u/a.png"]) == "/home/u/a.png "
    assert terminal.drop_text(["/home/u/my file.png", "/tmp/it's"]) == \
        "'/home/u/my file.png' '/tmp/it'\"'\"'s' "
    assert terminal.drop_text([]) == terminal.drop_text([""]) == ""


def test_terminal_tabs_show_when_there_is_somewhere_else_to_go():
    # D70: one tab per open terminal, only when switching means something.
    terminal = pytest.importorskip("arboretum.gui.terminal")
    assert not terminal.tabs_wanted([], None)
    assert not terminal.tabs_wanted([], "WEB")
    assert not terminal.tabs_wanted(["WEB/a"], "WEB/a")
    assert terminal.tabs_wanted(["WEB/a"], "WEB/b")        # a folder offering Open Terminal
    assert terminal.tabs_wanted(["WEB/a"], None)
    assert terminal.tabs_wanted(["WEB/a", ""], "WEB/a")


def test_terminal_tab_icon_comes_from_the_button_that_started_it():
    # D112: no process polling; the agent is the one the button typed.
    terminal = pytest.importorskip("arboretum.gui.terminal")
    for agent, command in terminal.AGENT_COMMANDS.items():
        assert terminal.Session("WEB/app", 1, command).agent == agent
    assert terminal.Session("WEB/app", 1).agent is None


def test_tabs_of_one_project_stay_together_and_move_by_drag():
    # D109: tabs grouped by project at the first tab's place; dragging
    # reorders inside a group or moves a whole group.
    terminal = pytest.importorskip("arboretum.gui.terminal")
    group = {"a1": "A", "b1": "B", "a2": "A", "f": "F", "b2": "B"}.get
    order = ["a1", "b1", "a2", "f", "b2"]
    assert terminal.tab_units(order, group) == [["a1", "a2"], ["b1", "b2"], ["f"]]
    move = terminal.move_tab
    assert move(order, group, "a2", "a1", after=False) == ["a2", "a1", "b1", "b2", "f"]
    assert move(order, group, "a1", "a2", after=True) == ["a2", "a1", "b1", "b2", "f"]
    # A group's tab never leaves its group (maintainer).
    assert move(order, group, "a1", "f", after=True) == ["a1", "a2", "b1", "b2", "f"]
    assert move(order, group, "b2", "a1", after=False) == ["a1", "a2", "b1", "b2", "f"]
    # A lone tab or a whole group moves among groups.
    assert move(order, group, "f", "a2", after=False) == ["f", "a1", "a2", "b1", "b2"]
    assert move(order, group, "b1", "a1", after=False, whole_src=True) == ["b1", "b2", "a1", "a2", "f"]
    assert move(order, group, "a1", "f", after=True, whole_src=True) == ["b1", "b2", "f", "a1", "a2"]
    assert move(order, group, "a1", "a2", after=True, whole_src=True) == ["a1", "a2", "b1", "b2", "f"]
    assert move(order, group, "a1", "a1", after=True) == ["a1", "a2", "b1", "b2", "f"]
    assert move(order, group, "gone", "a1", after=True) == ["a1", "a2", "b1", "b2", "f"]


def test_agent_button_types_its_command_once_the_shell_runs():
    # D110: the shell starts in the folder, then the agent's command is typed.
    from unittest.mock import Mock

    from arboretum.gui import terminal

    panel = terminal.TerminalPanel.__new__(terminal.TerminalPanel)
    panel.current = "WEB/app"
    panel.terms, panel.pids = {}, {}
    panel.kids, panel.watch = {}, Mock()
    panel._show = Mock()
    started = []

    def start(session):
        started.append(session)
        panel.terms[session] = Mock()
        return panel.terms[session]

    panel._start = start
    panel._open("WEB/app", terminal.AGENT_COMMANDS["claude"])
    panel._open("WEB/app")
    agent, plain = started
    assert agent.command == "claude --dangerously-skip-permissions" and plain.command is None
    panel._spawned(None, 4242, None, agent)
    panel._spawned(None, 4243, None, plain)
    term = panel.terms[agent]
    term.feed_child.assert_not_called()             # not before the prompt
    _signal, ready = term.connect.call_args.args
    ready(term)
    term.feed_child.assert_called_once_with(b"claude --dangerously-skip-permissions\n")
    term.disconnect.assert_called_once()
    panel.terms[plain].connect.assert_not_called()
    assert terminal.AGENT_COMMANDS["codex"] == "codex --yolo"
    assert terminal.AGENT_COMMANDS["opencode"] == "opencode --yolo"


def test_double_click_counts_presses_on_rebuilt_widgets():
    # The first click rebuilds the tab row; the second press, on a new
    # widget, still completes the double-click (maintainer).
    terminal = pytest.importorskip("arboretum.gui.terminal")
    dc = terminal.double_click
    fold = ("fold", "WEB/app")
    assert dc(None, fold, 2, 0, 400)
    assert not dc(None, fold, 1, 0, 400)
    assert dc((fold, 1000), fold, 1, 1300, 400)
    assert not dc((fold, 1000), fold, 1, 1500, 400)
    assert not dc((("fold", "WEB/other"), 1000), fold, 1, 1100, 400)
    assert not dc((("unfold", "WEB/app"), 1000), fold, 1, 1100, 400)


def test_close_group_asks_once_for_running_programs_then_each_unsaved_file(monkeypatch):
    from unittest.mock import Mock

    from arboretum.gui import terminal

    panel = terminal.TerminalPanel.__new__(terminal.TerminalPanel)
    panel.win = Mock()
    a1, a2 = terminal.Session("WEB/app", 1), terminal.Session("WEB/app", 2)
    other = terminal.Session("notes", 1)
    readme = Mock(path="WEB/app/README.md")
    readme.before_close.side_effect = lambda go: go()
    panel.order = [a1, other, a2, readme]
    panel._group = lambda i: "notes" if i is other else "WEB/app"
    panel._busy = lambda s: s is a2
    panel._end, panel.close_file = Mock(), Mock()
    confirm = Mock()
    monkeypatch.setattr(terminal.dialogs, "confirm", confirm)
    panel._close_group("WEB/app")
    panel._end.assert_not_called()                  # asked first
    confirm.call_args.args[-1]("close")
    assert [c.args[0] for c in panel._end.call_args_list] == [a1, a2]
    panel.close_file.assert_called_once_with(readme)
    panel._busy = lambda s: False
    panel._end.reset_mock()
    panel._close_group("notes")
    panel._end.assert_called_once_with(other)
    assert confirm.call_count == 1


def test_open_together_opens_the_linked_kinds_in_order_and_shows_the_first():
    # D111: the lines picked on the offer page, remembered in ui.json.
    from unittest.mock import Mock

    from arboretum.gui import terminal

    assert terminal.together_kinds(None) == ["claude", "codex", "opencode"]
    assert terminal.together_kinds([]) == []
    assert terminal.together_kinds(["opencode", "bogus", "terminal"]) == ["terminal", "opencode"]
    assert terminal.together_kinds("claude") == ["claude", "codex", "opencode"]

    panel = terminal.TerminalPanel.__new__(terminal.TerminalPanel)
    panel.current = "WEB/app"
    panel.terms, panel.recent, panel.used = {}, [], []
    panel.kids, panel.watch = {}, Mock()
    panel._show = Mock()
    on = {"terminal": True, "claude": False, "codex": True, "opencode": True}
    panel.links = {k: Mock(get_active=Mock(return_value=v)) for k, v in on.items()}

    def start(session):
        panel.terms[session] = Mock()
        panel.recent.append(session)
        return panel.terms[session]

    panel._start = start
    panel._open_together("WEB/app")
    assert [s.command for s in panel.terms] == [None, "codex --yolo", "opencode --yolo"]
    assert panel._selected("WEB/app").command is None     # the first linked is shown
    panel._open_together("WEB/other")            # not the folder shown: nothing
    assert len(panel.terms) == 3


def test_same_folder_sessions_survive_switch_close_and_late_exit():
    from unittest.mock import Mock

    from arboretum.gui.terminal import TerminalPanel

    panel = TerminalPanel.__new__(TerminalPanel)
    panel.win = Mock()
    panel.stack = Mock()
    panel.terms, panel.pids, panel.recent = {}, {}, []
    panel.kids, panel.watch = {}, Mock()
    panel.order, panel.used = [], []
    panel.current = ""
    panel._show = Mock()
    panel._fill_tabs = Mock()

    def start(session):
        panel.terms[session] = object()
        panel.recent.append(session)
        return panel.terms[session]

    panel._start = start
    panel._open("")
    panel._open("")
    first, second = panel.terms
    assert (first.number, second.number) == (1, 2)
    assert panel._visible() is panel.terms[second]
    panel._switch(first)
    assert panel._visible() is panel.terms[first]
    panel._end(second)
    assert panel._visible() is panel.terms[first]
    panel._open("")
    replacement = panel._visible()
    panel._exited(None, 0, second)
    assert panel._visible() is replacement
    panel._exited(None, 0, panel._selected(""))
    assert panel._visible() is panel.terms[first]
    assert panel._selected("other") is None


def test_editor_close_needs_successful_save_or_explicit_discard(monkeypatch):
    from unittest.mock import Mock

    from arboretum.gui import editor

    tab = editor.Editor.__new__(editor.Editor)
    tab.win = Mock()
    tab.doc = Mock(path="notes.md")
    tab.buffer = Mock()
    tab.buffer.get_modified.return_value = True
    tab.save = Mock(return_value=False)
    dialog = Mock()
    monkeypatch.setattr(editor.dialogs, "confirm", dialog)
    close = Mock()
    tab.before_close(close)
    respond = dialog.call_args.args[-1]
    close.assert_not_called()
    respond("save")
    close.assert_not_called()
    respond("discard")
    close.assert_called_once()
    tab.save.assert_called_once()
    tab.save.return_value = True
    respond("save")
    assert close.call_count == 2


def test_media_reopens_existing_tab_without_reading_it_as_text(tmp_path, monkeypatch):
    from unittest.mock import Mock

    from arboretum.gui import terminal

    panel = terminal.TerminalPanel.__new__(terminal.TerminalPanel)
    panel.files, panel.order = [], []
    panel.win = Mock()
    panel.stack = Mock()
    panel.show_file = Mock()
    ws = panel.win.ws
    ws.root = tmp_path
    ws.open_media.return_value = (tmp_path / "clip.mp4", "video")
    tab = Mock(path="clip.mp4", root=tmp_path)
    create = Mock(return_value=tab)
    monkeypatch.setattr(terminal, "MediaTab", create)
    assert panel.open_file("clip.mp4")
    assert panel.open_file("clip.mp4")
    create.assert_called_once_with(panel, "clip.mp4", tmp_path / "clip.mp4", "video")
    ws.open_document.assert_not_called()
    assert panel.files == [tab]
    assert panel.show_file.call_count == 2
    assert not panel.confirm_quit(Mock())


@pytest.mark.parametrize(("cwd", "folder", "reveal"), [
    ("work/app", "work/app", False),
    ("work/app/src/views", "work/app", False),
    ("work/app-old/src", "work/app", True),
    ("work/other", "work/app", True),
    ("work", "work/app", True),
    ("work/app/src", "", False),
])
def test_terminal_tab_keeps_browsing_position_inside_folder(cwd, folder, reveal):
    from unittest.mock import Mock

    from arboretum.gui.terminal import Session, TerminalPanel

    panel = TerminalPanel.__new__(TerminalPanel)
    panel.win = Mock(cwd=cwd)
    panel._show = Mock()
    session = Session(folder, 1)
    panel.terms = {session: object()}
    panel.recent = [session]
    panel.used = []
    panel._switch(session)
    if reveal:
        panel.win.reveal.assert_called_once_with(folder)
    else:
        panel.win.reveal.assert_not_called()
    assert panel.target == folder
    panel._show.assert_called_once_with(folder, focus=True)


def test_folder_bar_summary():
    from arboretum.syncrules import Signals

    assert labels.action_summary(Signals(changed=2)) == "2 changes"
    assert labels.action_summary(Signals(outgoing=1)) == "1 commit not pushed"
    assert labels.action_summary(Signals(incoming=2)) == "2 new commits on the remote"
    assert labels.action_summary(Signals(changed=1, outgoing=2, incoming=3)) == "1 change  ↑2  ↓3"


@pytest.mark.parametrize(("changed", "ahead", "behind", "mode"), [
    (1, 0, 0, "COMMIT"), (0, 2, 0, "PUSH"), (0, 0, 3, "PULL"),
    (0, 1, 2, "SYNC"), (1, 1, 2, "COMMIT"),
])
def test_folder_action_in_subfolder_and_after_leaving_repo(changed, ahead, behind, mode):
    from unittest.mock import Mock

    from arboretum.gui.window import MainWindow
    from arboretum.syncrules import Mode

    win = Mock()
    win.sync_settings.get_visible.return_value = False
    win.statuses = {"repo": RepoStatus(branch="main", upstream="origin/main", ahead=ahead, behind=behind,
                                      changed=changed, untracked=0, conflicted=0, in_progress=None,
                                      initial=False)}
    MainWindow._update_banner(win, "repo")
    win.bar.set_visible.assert_called_with(True)
    MainWindow._banner_clicked(win)
    win.on_sync.assert_called_once_with("repo", Mode[mode])
    MainWindow._update_banner(win, None)
    win.bar.set_visible.assert_called_with(False)
    MainWindow._banner_clicked(win)
    assert win.on_sync.call_count == 1
    win.sync_settings.get_visible.return_value = True
    MainWindow._update_banner(win, None)
    win.bar.set_visible.assert_called_with(True)
    win.banner.set_visible.assert_called_with(False)


def test_overview_rows_keep_each_repos_alerts_together():
    from arboretum.syncrules import overview

    def status(**kw):
        return RepoStatus(branch="main", upstream="origin/main", **kw)

    statuses = {
        "WEB/shop": status(changed=2, ahead=3, behind=1),
        "TOOLS/shop": status(behind=2),
        "other": status(conflicted=1),
        "failed": status(),
        "new": RepoStatus(branch="topic", upstream=None),
        "clean": status(),
    }
    ov = overview(statuses, {"failed"})
    rows = list(labels.overview_rows(ov, statuses))
    assert [path for path, _ in rows] == ["failed", "other", "WEB/shop", "new", "TOOLS/shop"]
    badges = {path: [text for _, text, _ in pills] for path, pills in rows}
    assert badges["failed"] == ["Needs a look"]
    assert badges["other"] == ["conflicts", "✎ 1 change"]
    assert badges["WEB/shop"] == ["Remote +1", "↑ 3 not pushed", "✎ 2 changes"]
    assert badges["TOOLS/shop"] == ["Remote +2"]
    assert badges["new"] == ["not on GitHub yet"]
    many = {f"repo-{n}": status(changed=1) for n in range(20)}
    assert len(list(labels.overview_rows(overview(many), many))) == len(many)


def test_selected_repo_action_tracks_selection_and_late_status_results():
    from types import SimpleNamespace
    from unittest.mock import Mock

    from arboretum.browse import Item, Kind
    from arboretum.disk import DiskState
    from arboretum.gui.window import MainWindow
    from arboretum.syncrules import Mode

    win = Mock(cwd="WEB", term=None)
    win.ws.tree.entry_containing.return_value = None
    win._refresh_banner = lambda: MainWindow._refresh_banner(win)
    win._update_banner = lambda repo: MainWindow._update_banner(win, repo)
    win.statuses = {}

    def select(name, state=DiskState.FETCHED):
        win.selected_row.return_value = SimpleNamespace(item=Item(name, "WEB/" + name, Kind.REPO, state))
        MainWindow._selection_changed(win)

    select("first")
    select("second")
    assert win._banner_action is None
    win.statuses = {
        "WEB/first": RepoStatus(branch="main", upstream="origin/main", changed=1),
        "WEB/second": RepoStatus(branch="main", upstream="origin/main", ahead=2),
        "WEB/clean": RepoStatus(branch="main", upstream="origin/main"),
    }
    win._refresh_banner()
    MainWindow._banner_clicked(win)
    win.on_sync.assert_called_once_with("WEB/second", Mode.PUSH)
    select("first")
    MainWindow._banner_clicked(win)
    win.on_sync.assert_called_with("WEB/first", Mode.COMMIT)
    assert win.cwd == "WEB"
    select("clean")
    assert win._banner_action is None
    select("first", DiskState.PLACEHOLDER)
    assert win._banner_action is None
    win.selected_row.return_value = None
    MainWindow._selection_changed(win)
    assert win._banner_action is None
    win.cwd = "WEB/first/src"
    win.ws.tree.entry_containing.return_value = SimpleNamespace(path="WEB/first")
    win.selected_row.return_value = SimpleNamespace(item=Item("a", "WEB/first/src/a", Kind.FILE))
    MainWindow._selection_changed(win)
    assert win._banner_action == ("WEB/first", Mode.COMMIT)


def test_folding_the_plan_limits_swaps_the_two_forms_and_reports_the_choice():
    # D114
    from unittest.mock import Mock

    from arboretum.gui import quota

    panel = Mock(folded=False)
    panel.set_folded = lambda folded: quota.QuotaPanel.set_folded(panel, folded)
    for folded in (True, False):
        quota.QuotaPanel._fold_clicked(panel)
        panel.full.set_visible.assert_called_with(not folded)
        panel.line.set_visible.assert_called_with(folded)
        panel.on_fold.assert_called_with(folded)


def test_only_the_last_visible_limit_card_makes_room_for_the_fold_button():
    # D115
    from unittest.mock import Mock

    from arboretum.gui import quota

    cards = {name: Mock() for name in ("claude", "codex", "opencode")}
    cards["opencode"].get_visible.return_value = False
    quota.QuotaPanel._make_room(Mock(cards=cards))
    cards["claude"].head.set_margin_end.assert_called_once_with(0)
    cards["codex"].head.set_margin_end.assert_called_once_with(quota.FOLD_ROOM)


def test_the_folded_limits_show_bars_only_where_they_fit():
    # D117
    from unittest.mock import Mock

    from arboretum.gui import quota

    bars, numbers = Mock(), Mock()
    bars.measure.return_value = (300, 300, -1, -1)
    numbers.measure.return_value = (120, 120, -1, -1)
    layout = quota._FirstThatFits()
    for width, shown, hidden in ((300, bars, numbers), (299, numbers, bars), (50, numbers, bars)):
        shown.allocate.reset_mock()
        hidden.allocate.reset_mock()
        layout.do_allocate([bars, numbers], width, 28, -1)
        shown.set_child_visible.assert_called_with(True)
        hidden.set_child_visible.assert_called_with(False)
        shown.allocate.assert_called_once_with(width, 28, -1, None)
        hidden.allocate.assert_not_called()
    # The narrow form decides how small the window can get.
    assert layout.do_measure([bars, numbers], quota.Gtk.Orientation.HORIZONTAL, -1)[:2] == (120, 300)
