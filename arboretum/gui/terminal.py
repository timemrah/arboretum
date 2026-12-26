"""The terminal side panel (D49): independent shells per folder, started in the
folder when the user asks for it (Open Terminal, D66) and kept running while
the user looks at other folders, so coming back finds the shell as it was left.

VTE is optional at import time: without it the window hides the Terminal
button and everything else works (and macOS/Windows builds have no VTE)."""

from __future__ import annotations

import os
import shlex
import signal
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Graphene, Gtk, Pango

from arboretum import agents, browse, disk, paths
from arboretum.gui import dialogs, follow, labels
from arboretum.gui.agentwatch import AgentWatch, when_gone
from arboretum.gui.editor import Editor, FileTab, apply_scheme
from arboretum.gui.i18n import _
from arboretum.gui.media import MediaTab
from arboretum.gui.preview import MarkdownPage

try:
    import gi

    gi.require_version("Vte", "3.91")
    from gi.repository import Vte
except (ImportError, ValueError):
    Vte = None

AVAILABLE = Vte is not None
SCROLLBACK = 10000


def user_shell() -> str:
    shell = os.environ.get("SHELL")
    if not shell:
        try:
            import pwd  # POSIX only; this module also loads on Windows (D87)
            shell = pwd.getpwuid(os.getuid()).pw_shell
        except (ImportError, KeyError):
            shell = ""
    return shell if shell and os.access(shell, os.X_OK) else "/bin/sh"


def drop_text(files: list[str]) -> str:
    """What a drop of files types into the shell (D68): each path quoted for
    the shell, separated by spaces, with a space after, as GNOME Terminal
    does; a program reading the paste (Claude Code shows a dropped image as
    an image) sees the same."""
    return "".join(shlex.quote(f) + " " for f in files if f)


def hang_up(pid: int, pty) -> None:
    """SIGHUP to the shell and to what runs in its foreground, each in its own
    process group (VTE starts the shell in a session of its own). Never the
    app's own group."""
    groups = set()
    try:
        groups.add(os.getpgid(pid))
    except OSError:
        return      # already gone
    if pty is not None:
        try:
            groups.add(os.tcgetpgrp(pty.get_fd()))
        except OSError:
            pass
    groups.discard(os.getpgrp())
    for group in groups:
        try:
            os.killpg(group, signal.SIGHUP)
        except OSError:
            pass
    if not groups:
        try:
            os.kill(pid, signal.SIGHUP)
        except OSError:
            pass


def tabs_wanted(open_paths: list[str], current: str | None) -> bool:
    """The tab row shows when there is somewhere else to go (D70): two or more
    terminals, or one while the panel shows a folder without its own."""
    return len(open_paths) > 1 or (len(open_paths) == 1 and current not in open_paths)


# The coding agents the panel starts (D110). A tab started for one shows
# its icon (D109); it is taken from the button, not read from the running
# processes, so nothing polls (maintainer, D112).
AGENT_NAMES = {"claude": "Claude Code", "codex": "Codex", "opencode": "OpenCode"}
AGENT_ICONS = {a: f"arboretum-{a}" for a in AGENT_NAMES}
# What the offer page's agent buttons type into a new shell (maintainer,
# D110): each agent with its own "ask nothing" switch, as the maintainer
# runs them. Typed rather than spawned, so quitting the agent leaves the
# shell open in the folder.
AGENT_COMMANDS = {
    "claude": "claude --dangerously-skip-permissions",
    "codex": "codex --yolo",
    "opencode": "opencode --yolo",
}


def tab_units(order: list, group_of) -> list[list]:
    """The tab row as drawn (D109): every tab of one project together, at
    the place of the project's first tab, in the order the user left them."""
    units: list[list] = []
    at: dict = {}
    for item in order:
        key = group_of(item)
        if key in at:
            units[at[key]].append(item)
        else:
            at[key] = len(units)
            units.append([item])
    return units


def move_tab(order: list, group_of, src, dst, after: bool, whole_src: bool = False) -> list:
    """The tab order after dropping *src* before or *after* *dst*. A tab
    of a group moves only inside its group; a whole group (*whole_src*, or
    a tab alone) moves only among groups and lone tabs, landing before or
    after *dst*'s group (maintainer, D109). Any other drop changes nothing."""
    units = tab_units(order, group_of)

    def flat():
        return [x for u in units for x in u]

    if src is dst or not any(src in u for u in units) or not any(dst in u for u in units):
        return flat()
    su = next(u for u in units if src in u)
    du = next(u for u in units if dst in u)
    if whole_src or len(su) == 1:
        if su is not du:
            units.remove(su)
            units.insert(units.index(du) + (1 if after else 0), su)
        return flat()
    if su is du:
        su.remove(src)
        su.insert(su.index(dst) + (1 if after else 0), src)
    return flat()


class TabRef(GObject.Object):
    """What a dragged tab carries: a type of its own, so neither the shell
    nor a text editor takes the drop as text."""

    def __init__(self, item, whole: bool):
        super().__init__()
        self.item = item
        self.whole = whole


def tab_label(text: str, most: int):
    """A tab's name: cut only past 12 letters, so a crowded tab row
    scrolls rather than turn short names into dots."""
    if len(text) <= 12:
        return Gtk.Label(label=text, visible=bool(text))      # no gap beside a bare icon
    return Gtk.Label(label=text, ellipsize=Pango.EllipsizeMode.END, width_chars=12, max_width_chars=most)


def short(text: str, most: int) -> str:
    return text if len(text) <= most else text[:most - 1].rstrip() + "…"


def double_click(last: tuple | None, token: tuple, n: int, now: int, limit: int) -> bool:
    """A press is the second of a double-click: GTK counted it so, or the
    previous press was on the same thing (*token*) within *limit* ms."""
    if n >= 2:
        return True
    return last is not None and last[0] == token and 0 <= now - last[1] <= limit


# What Open Together can start, in the order it opens them; "terminal" is
# a plain shell (maintainer, D111).
KINDS = ("terminal", *AGENT_COMMANDS)


def kind_command(kind: str) -> str | None:
    return AGENT_COMMANDS.get(kind)


def together_kinds(saved) -> list[str]:
    """The kinds linked to Open Together, from ui.json: known ones only, in
    opening order; the three agents until the user picks (D111)."""
    if not isinstance(saved, list):
        return list(AGENT_COMMANDS)
    return [k for k in KINDS if k in saved]


@dataclass(eq=False)
class Session:
    # Identity survives late VTE callbacks even when a number is reused.
    path: str
    number: int
    command: str | None = None      # typed in once the shell has started (D110)
    # A session some agent opened (D119): its tab is there before anything
    # is shown in it, and a terminal starts only when the user picks it.
    child: agents.Child | None = None
    opener: Session | None = None
    running: bool = False
    # From the window title the agent sets (D120).
    topic: str = ""
    working: bool | None = None
    # In the shell's environment, so what is opened in it can be traced back.
    mark: str = field(default_factory=lambda: uuid.uuid4().hex)

    @property
    def agent(self) -> str | None:
        """The agent this terminal was started for: its tab's icon (D112)."""
        if self.child is not None:
            return self.child.agent
        return next((a for a, c in AGENT_COMMANDS.items() if c == self.command), None)


class TerminalPanel:
    """Owns an Adw.ToolbarView (a final type, so not subclassed): `view`.
    The window says which repo to show (`follow`) and whether the panel is on
    screen (`set_shown`); shells start only while it is on screen."""

    def __init__(self, win):
        self.win = win
        self.view = Adw.ToolbarView()
        self.terms: dict[Session, Vte.Terminal] = {}
        self.pids: dict[Session, int] = {}      # the shell of each terminal
        self.recent: list[Session] = []  # most recently selected last
        self.target: str | None = None      # repo the panel should show
        # What the left side last pointed at: a refresh repeats it, and
        # repeating it must not undo a tab the user picked (D72).
        self.followed: str | None = None
        self.current: str | None = None     # repo the panel shows
        self.shown = False
        self.files: list[FileTab] = []
        self.active_file: FileTab | None = None
        # Every tab, terminals and files, in the order the user arranged
        # them by dragging (D109); `used` is the same tabs, last used last.
        self.order: list = []
        self.used: list = []
        self.dragging = False
        self.drag_ref: TabRef | None = None
        self._marked: Gtk.Widget | None = None
        self._last_press: tuple | None = None   # (token, ms) of the last group click
        # Popovers opened from the tab row; while one is open the row is not
        # rebuilt, which would destroy it under the pointer (maintainer).
        self._row_popovers: list[Gtk.Popover] = []
        self._row_stale = False
        # Per drop target widget: (tab, its group's widget, a group member);
        # and each tab's group as drawn. Both rebuilt with the row.
        self._ctx: dict = {}
        self._unit_of: dict = {}
        # Groups the user folded into one tab, by project (D109).
        self.collapsed: set[str] = set()
        # Sessions opened by agents, by the agent's session id; None once
        # the user closed the tab, so it does not come back (D119).
        self.kids: dict[str, Session | None] = {}
        # Should the app itself have been started by an agent, its shells
        # must not look opened by that one.
        for name in agents.OPENER_IDS.values():
            os.environ.pop(name, None)
        self.watch = AgentWatch(self._scan_agents, self._agents_found)

        # The header reads like the folder's row in the list: mark, name and
        # badges side by side at the left (D53, D67), so the badges no longer
        # squeeze the name to a few letters in a narrow panel (D79). The
        # path is the name's tooltip.
        header = Adw.HeaderBar(show_title=False)
        # What the shell sits in, at a glance (D53, coloured as in D61).
        self.kind = Gtk.Image(visible=False)
        self.title = Gtk.Label(label=_("Terminal"), css_classes=["heading"], xalign=0,
                               ellipsize=Pango.EllipsizeMode.END, width_chars=4)
        # The row's badges as the list shows them: branch, what waits, "Not
        # downloaded", ... (D61, maintainer D67).
        self.badges = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER, visible=False)
        title_box = Gtk.Box(spacing=8, margin_start=4)
        for w in (self.kind, self.title, self.badges):
            title_box.append(w)
        header.pack_start(title_box)
        # + asks what to start in this folder: a shell or an agent (D110).
        choices = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        new_menu = Gtk.Popover(child=choices, has_arrow=True)
        kinds = [("utilities-terminal-symbolic", _("Terminal"), None),
                 *((AGENT_ICONS[a], AGENT_NAMES[a], c) for a, c in AGENT_COMMANDS.items())]
        for icon, name, command in kinds:
            content = Gtk.Box(spacing=8)
            content.append(Gtk.Image(icon_name=icon))
            content.append(Gtk.Label(label=name, xalign=0))
            btn = Gtk.Button(child=content, css_classes=["flat"], tooltip_text=command)
            btn.connect("clicked", lambda *_a, c=command: (new_menu.popdown(), self._open(self.current, c)))
            choices.append(btn)
        # The same Open Together as the offer page, with its linked kinds.
        self.menu_together = Gtk.Button(css_classes=["flat"])
        self.menu_together.connect("clicked",
                                   lambda *_a: (new_menu.popdown(), self._open_together(self.current)))
        choices.append(Gtk.Separator())
        choices.append(self.menu_together)
        self.new_btn = Gtk.MenuButton(icon_name="list-add-symbolic", visible=False, popover=new_menu,
                                      tooltip_text=_("New Terminal in This Folder"))
        header.pack_end(self.new_btn)
        self.save_btn = Gtk.Button(label=_("Save"), visible=False, tooltip_text=_("Save (Ctrl+S)"))
        self.save_btn.connect("clicked",
                              lambda *_a: isinstance(self.active_file, Editor) and self.active_file.save())
        header.pack_end(self.save_btn)
        self.mode_switch = Gtk.StackSwitcher(visible=False, valign=Gtk.Align.CENTER)
        header.pack_end(self.mode_switch)
        self.view.add_top_bar(header)
        # One tab per open terminal: moving between projects without walking
        # the folders (maintainer, D70).
        self.tabs = Gtk.Box(spacing=4)
        self.tab_row = Gtk.ScrolledWindow(child=self.tabs, visible=False, propagate_natural_height=True,
                                          hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                                          vscrollbar_policy=Gtk.PolicyType.NEVER, css_classes=["termtabs"])
        self.view.add_top_bar(self.tab_row)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE, vexpand=True)
        self.stack.add_named(Adw.StatusPage(
            icon_name="utilities-terminal-symbolic", title=_("No folder selected"),
            description=_("Click a folder in the list, or open one, then Open Terminal. "
                          "Each folder keeps its own terminal."),
            css_classes=["compact"]), "none")
        # A folder without a shell offers one; clicking through folders on the
        # way somewhere must not leave a shell in each (maintainer, D66).
        self.open_btn = Gtk.Button(label=_("Open Terminal"),
                                   css_classes=["pill", "suggested-action"])
        self.open_btn.connect("clicked", lambda *_a: self._open(self.current))
        # Starting a coding agent in the folder is one click (D110). Each
        # row is linked by a line to Open Together at the right; a click on
        # a line links or unlinks that row, remembered for every project
        # (maintainer, D111).
        offer_box = Gtk.Grid(row_spacing=6, row_homogeneous=True, halign=Gtk.Align.CENTER)
        self.links: dict[str, Gtk.ToggleButton] = {}
        linked = together_kinds(self.win._ui.get("open_together"))
        for row, kind in enumerate(KINDS):
            if kind == "terminal":
                btn = self.open_btn
            else:
                content = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
                content.append(Gtk.Image(icon_name=AGENT_ICONS[kind]))
                content.append(Gtk.Label(label=AGENT_NAMES[kind]))
                btn = Gtk.Button(child=content, tooltip_text=kind_command(kind), css_classes=["pill"])
                btn.connect("clicked", lambda *_a, k=kind: self._open(self.current, kind_command(k)))
            offer_box.attach(btn, 0, row, 1, 1)
            link = Gtk.ToggleButton(child=Gtk.Box(css_classes=["link-line"], valign=Gtk.Align.CENTER,
                                                  hexpand=True),
                                    active=kind in linked, css_classes=["link"],
                                    tooltip_text=_("Open together: on or off"))
            link.connect("toggled", self._link_toggled)
            self.links[kind] = link
            offer_box.attach(link, 1, row, 1, 1)
        self.together = Gtk.Button(css_classes=["together"])
        self.together.connect("clicked", lambda *_a: self._open_together(self.current))
        offer_box.attach(self.together, 2, 0, 1, len(KINDS))
        self._fill_together()
        self.offer = Adw.StatusPage(icon_name="utilities-terminal-symbolic", child=offer_box,
                                    css_classes=["compact"])
        self.stack.add_named(self.offer, "offer")
        again = Gtk.Button(label=_("Open Again"), halign=Gtk.Align.CENTER, css_classes=["pill"])
        again.connect("clicked", lambda *_a: self._open(self.current))
        self.ended = Adw.StatusPage(icon_name="utilities-terminal-symbolic", title=_("Terminal closed"),
                                    child=again, css_classes=["compact"])
        self.stack.add_named(self.ended, "ended")
        self.view.set_content(self.stack)

        group = Gio.SimpleActionGroup()
        for name, fn in (("copy", self.copy), ("paste", self.paste)):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda *_a, fn=fn: fn())
            group.add_action(a)
        self.view.insert_action_group("term", group)
        # A folded group's drop-down: the tab it shows.
        tabs = Gio.SimpleActionGroup()
        self.show_action = Gio.SimpleAction.new_stateful("show", GLib.VariantType("i"), GLib.Variant("i", -1))
        self.show_action.connect("change-state", self._show_member)
        tabs.add_action(self.show_action)
        close_group = Gio.SimpleAction.new("close-group", GLib.VariantType("s"))
        close_group.connect("activate", lambda _a, v: self._close_group(v.get_string()))
        tabs.add_action(close_group)
        self.view.insert_action_group("tabs", tabs)
        self.menu = Gio.Menu()
        self.menu.append(_("Copy"), "term.copy")
        self.menu.append(_("Paste"), "term.paste")

        style = Adw.StyleManager.get_default()
        style.connect("notify::dark", self._theme_changed)

    def _theme_changed(self, style, _prop):
        for term in self.terms.values():
            self._colour(term)
        for tab in self.files:
            if isinstance(tab, Editor):
                apply_scheme(tab.buffer, style.get_dark())
                if isinstance(tab.page, MarkdownPage):
                    tab.page.refresh()

    # ---- what the window calls -------------------------------------------

    def follow(self, path: str | None) -> None:
        """The repo the user is looking at; None keeps the one shown."""
        if path is None or path == self.followed:
            return
        self.followed = path
        self.target = path
        if self.shown:
            self._show(path)

    def set_shown(self, shown: bool, focus: bool = False) -> None:
        self.shown = shown
        self.win.agents_changed()
        if shown:
            if self.active_file:
                self.show_file(self.active_file)
            else:
                self._show(self.target, focus=focus)

    def open_file(self, path: str) -> bool:
        ws = self.win.ws
        for tab in self.files:
            if tab.path == path and tab.root == ws.root:
                self.show_file(tab)
                return True
        media = ws.open_media(path)
        if media:
            tab = MediaTab(self, path, *media)
        else:
            doc = ws.open_document(path)
            if doc is None:
                return False
            tab = Editor(self, doc)
        self.files.append(tab)
        self.order.append(tab)
        if hasattr(tab.tab, "get_first_child"):
            self._drag_source(tab.tab.get_first_child(), tab)
            self._drop_target(tab.tab)
        self.stack.add_child(tab.page)
        self.show_file(tab)
        return True

    def show_file(self, tab: FileTab) -> None:
        self.active_file = tab
        self._touch(tab)
        self.current = None
        self.kind.set_from_icon_name(tab.icon)
        self.kind.set_css_classes([])
        self.kind.set_tooltip_text(None)
        self.kind.set_visible(True)
        self.title.set_label(Path(tab.path).name)
        self.title.set_width_chars(6)
        self.title.set_tooltip_text(self.win.display_path(tab.path))
        self._fill_badges([])
        self.save_btn.set_sensitive(isinstance(tab, Editor) and tab.buffer.get_modified())
        self._fill_tabs()
        self.stack.set_visible_child(tab.page)
        tab.view.grab_focus()

    def close_file(self, tab: FileTab) -> None:
        self.files.remove(tab)
        self._forget(tab)
        self.stack.remove(tab.page)
        if self.active_file is not tab:
            self._fill_tabs()
        elif self.files:
            self.show_file(self.files[-1])
        else:
            self._show(self.target, focus=True)

    def confirm_quit(self, quit_app) -> bool:
        pending = [e for e in self.files if isinstance(e, Editor) and e.buffer.get_modified()]
        if not pending:
            return False
        self.win.present()
        self.win.term_btn.set_active(True)

        def advance():
            if pending:
                editor = pending.pop(0)
                self.show_file(editor)
                editor.before_close(advance)
            else:
                quit_app()

        advance()
        return True

    def prune(self) -> None:
        """Close the shells of repos whose folder is gone (removed from the
        computer, renamed, moved): a shell left in a trashed folder would let
        the user work in the trash without noticing."""
        root = self.win.ws.root if self.win.ws.cfg.root else None
        for session in [i for i in self.order if isinstance(i, Session)]:
            if root is None or not (root / session.path).is_dir():
                self._close(session)
        if self.followed is not None and (root is None or not (root / self.followed).is_dir()):
            self.followed = None
        if self.target is not None and (root is None or not (root / self.target).is_dir()):
            self.target = None
            if self.shown and self.active_file is None:
                self._show(None)

    # ---- inside --------------------------------------------------------

    def _selected(self, path: str | None) -> Session | None:
        return next((s for s in reversed(self.recent) if s.path == path), None)

    def _show(self, path: str | None, focus: bool = False) -> None:
        self.active_file = None
        self.current = path
        self._fill_tabs()
        if path is None:
            self.title.set_label(_("Terminal"))
            self.title.set_width_chars(-1)
            self.title.set_tooltip_text(None)
            self.kind.set_visible(False)
            self._fill_badges([])
            self.stack.set_visible_child_name("none")
            return
        name = Path(path).name if path else Path(self.win.ws.cfg.root).name
        self.title.set_label(name)
        # The name stays readable beside the badges: up to 14 letters are
        # never cut, so a narrow panel makes room by being a little wider.
        self.title.set_width_chars(min(len(name), 14))
        self.title.set_tooltip_text(self.win.display_path(path))
        self._mark(path)
        session = self._selected(path)
        if session is None:
            self.offer.set_title(_("No terminal here yet"))
            self.offer.set_description(self.win.display_path(path))
            self.stack.set_visible_child_name("offer")
            if focus:
                self.open_btn.grab_focus()      # Enter opens it
            return
        self.stack.set_visible_child_name(self._page(session))
        if focus:
            self.terms[session].grab_focus()

    def _open(self, path: str | None, command: str | None = None) -> Session | None:
        """Open Terminal (D66): start the folder's shell and go to it, with
        *command* typed in once it runs (D110)."""
        if path is None or path != self.current:
            return None
        session = Session(path, self._free_number(path), command)
        if self._start(session) is None:
            return None
        self._show(path, focus=True)
        return session

    def _linked(self) -> list[str]:
        return [k for k in KINDS if self.links[k].get_active()]

    def _link_toggled(self, _btn) -> None:
        self.win._ui["open_together"] = self._linked()
        self.win._save_ui()
        self._fill_together()

    def _fill_together(self) -> None:
        """Open Together shows what it opens: the linked kinds' icons."""
        kinds = self._linked()
        for btn, vertical in ((self.together, True), (self.menu_together, False)):
            way = Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL
            content = Gtk.Box(orientation=way, spacing=6 if vertical else 8, valign=Gtk.Align.CENTER,
                              halign=Gtk.Align.CENTER if vertical else Gtk.Align.START)
            icons = Gtk.Box(orientation=way, spacing=4 if vertical else 2, halign=Gtk.Align.CENTER)
            for kind in kinds:
                icons.append(Gtk.Image(icon_name=AGENT_ICONS.get(kind, "utilities-terminal-symbolic")))
            icons.set_visible(bool(kinds))
            content.append(icons)
            content.append(Gtk.Label(label=_("Open Together"), justify=Gtk.Justification.CENTER,
                                     wrap=vertical, max_width_chars=8 if vertical else -1))
            btn.set_child(content)
            btn.set_sensitive(bool(kinds))
            btn.set_tooltip_text("\n".join(kind_command(k) or _("Terminal") for k in kinds) or
                                 _("Turn on a line to choose what opens together"))

    def _open_together(self, path: str | None) -> None:
        """Every linked kind at once, each in its own shell, tabs in the
        usual order; the first is the one shown (maintainer, D111)."""
        opened = [s for k in self._linked() if (s := self._open(path, kind_command(k))) is not None]
        if opened and opened[0] in self.recent:
            self.recent.remove(opened[0])
            self.recent.append(opened[0])
            self._touch(opened[0])
            self._show(path, focus=True)

    def refresh_mark(self) -> None:
        """The window read new git statuses: recolour the marks."""
        if self.current is not None:
            self._mark(self.current)
        self._fill_tabs()

    def _switch(self, session: Session) -> None:
        """Reveal the terminal folder only when browsing outside it (D104)."""
        if session.child is not None and session not in self.terms and not self._view(session):
            return
        if session not in self.terms:
            return
        self.recent.remove(session)
        self.recent.append(session)
        self._touch(session)
        path = session.path
        if not paths.is_within(self.win.cwd, path):
            self.win.reveal(path)
        # Selecting the row makes the panel follow it already; set it again
        # in case the row is not in the list (the panel must not move).
        self.target = path
        self._show(path, focus=True)

    def shown_item(self):
        """The tab on screen: a terminal, a file, or None."""
        return (self.active_file or self._selected(self.current)) if self.shown else None

    def agent_units(self) -> list[tuple[str, list[Session]]]:
        """The agents of each tab group, in the tab row's order (D120)."""
        units = tab_units(self.order, self._group)
        return [(self._group(u[0]), [i for i in agents.nest(u, lambda i: getattr(i, "opener", None))
                                     if isinstance(i, Session) and i.agent]) for u in units]

    def _titled(self, term, _name, session: Session) -> None:
        """Agents turn a sign in their title several times a second: only a
        new subject or state is news."""
        if session.agent is None:
            return
        news = agents.read_title(session.agent, term.dup_termprop_string(Vte.TERMPROP_XTERM_TITLE)[0] or "")
        if news != (session.topic, session.working):
            session.topic, session.working = news
            self.win.agents_changed()

    def _fill_tabs(self) -> None:
        self.win.agents_changed()
        # Status refreshes and the agent poll rebuild the row every few
        # seconds; a drop-down open on it would close by itself (found by the
        # maintainer). Wait until it closes.
        self._row_popovers = [p for p in self._row_popovers if p.get_parent() is not None]
        if any(p.get_visible() for p in self._row_popovers):
            self._row_stale = True
            return
        box = self.tabs
        while (child := box.get_first_child()) is not None:
            box.remove(child)
        active = self._selected(self.current)
        self.new_btn.set_visible(active is not None)
        open_paths = [s.path for s in self.terms]
        page = self.active_file.page if self.active_file else None
        modes = page.stack if isinstance(page, MarkdownPage) else None
        self.mode_switch.set_stack(modes)
        self.mode_switch.set_visible(modes is not None)
        self.save_btn.set_visible(isinstance(self.active_file, Editor))
        shown = (bool(self.files) or any(self.kids.values()) or
                 tabs_wanted(open_paths, self.current))
        self.tab_row.set_visible(shown)
        if not shown:
            return
        current = self.active_file or active
        keys = {item: self._group(item) for item in self.order}
        units = [agents.nest(u, lambda i: getattr(i, "opener", None))
                 for u in tab_units(self.order, keys.get)]
        self.collapsed &= {keys[u[0]] for u in units if len(u) > 1}
        self._ctx, self._unit_of = {}, {}
        for unit in units:
            for item in unit:
                self._unit_of[item] = unit
            if len(unit) == 1:
                tab = self._tab(unit[0], current, None, open_paths)
                self._ctx[tab] = (unit[0], tab, False)
                box.append(tab)
                continue
            key = keys[unit[0]]
            if key in self.collapsed:
                tab = self._folded(key, unit, current, open_paths)
                self._ctx[tab] = (unit[0], tab, False)
                box.append(tab)
                continue
            classes = ["termgroup", "current"] if current in unit else ["termgroup"]
            group = Gtk.Box(spacing=2, css_classes=classes)
            self._drop_target(group)
            self._ctx[group] = (unit[0], group, False)
            head = self._group_head(key, unit)
            self._ctx[head] = (unit[0], group, False)
            group.append(head)
            for i, item in enumerate(unit):
                if getattr(item, "opener", None) in unit:
                    group.append(self._link(item, direct=unit[i - 1] is item.opener))
                tab = self._tab(item, current, key, open_paths)
                self._ctx[tab] = (item, group, True)
                group.append(tab)
            self._group_menu(group, key)
            box.append(group)

    def _root_name(self) -> str:
        return Path(self.win.ws.cfg.root).name if self.win.ws.cfg.root else ""

    def _group(self, item) -> str:
        """The project a tab belongs to (D109): the tree repo containing it,
        else the git work tree, else the terminal's folder or the file's."""
        ws = self.win.ws
        path = item.path
        entry = ws.tree.entry_containing(path) if path else None
        if entry is not None:
            return entry.path
        top = browse.git_top(ws.root, path)
        if top is not None:
            return top
        return path if isinstance(item, Session) else paths.parent(path)

    def _group_head(self, key: str, unit: list) -> Gtk.Widget:
        icon, classes, _tip = self._mark_info(key)
        content = Gtk.Box(spacing=6)
        content.append(Gtk.Image(icon_name=icon, css_classes=[c for c in classes if c != "folder-mark"]))
        content.append(tab_label(Path(key).name if key else self._root_name(), 20))
        tip = self.win.display_path(key) + "\n" + _("Double-click to fold the group")
        head = Gtk.Button(child=content, css_classes=["flat", "termgroup-head"], tooltip_text=tip)
        head.connect("clicked", lambda *_a: self._pick(max(unit, key=self._last_used)))
        self._on_double_click(head, ("fold", key), lambda: self._collapse(key))
        self._drag_source(head, unit[0], whole=True)
        self._drop_target(head)
        return head

    def _tab(self, item, current, key: str | None, open_paths: list[str]) -> Gtk.Widget:
        """One tab; *key* is its group's project, None for a tab alone."""
        if not isinstance(item, Session):
            tab = item.tab
            if (parent := tab.get_parent()) is not None:
                parent.remove(tab)
            if item is current:
                tab.add_css_class("current")
            else:
                tab.remove_css_class("current")
            return tab
        session = item
        icon, classes, label = self._look(session, key, open_paths)
        content = Gtk.Box(spacing=6)
        content.append(Gtk.Image(icon_name=icon, css_classes=classes))
        content.append(tab_label(label, 20))
        tip = self._tip(session)
        tab = Gtk.Box(css_classes=["termtab", "current"] if session is current else ["termtab"])
        btn = Gtk.Button(child=content, css_classes=["flat"], tooltip_text=tip)
        btn.connect("clicked", lambda *_a: self._switch(session))
        close = Gtk.Button(icon_name="window-close-symbolic", valign=Gtk.Align.CENTER,
                           css_classes=["flat", "circular", "termtab-close"],
                           tooltip_text=_("Close Tab (the agent keeps running)") if session.running
                           else _("Close Terminal"))
        close.connect("clicked", lambda *_a: self._ask_close(session))
        tab.append(btn)
        tab.append(close)
        self._drag_source(btn, session)
        self._drop_target(tab)
        return tab

    def _link(self, session: Session, direct: bool) -> Gtk.Widget:
        """The line from the agent that opened *session* to its tab (D119):
        straight from the tab before it, or coming from further left."""
        return Gtk.Image(icon_name="arboretum-link-symbolic" if direct else "arboretum-branch-symbolic",
                         css_classes=["agent-link", "running"] if session.running else ["agent-link"],
                         tooltip_text=self._tip(session))

    def _look(self, item, key: str | None, open_paths: list[str]) -> tuple[str, list[str], str]:
        """Icon, its classes and label of a tab; *key* as in `_tab`. No
        numbers (maintainer): in a group a terminal is its icon, plus its
        subfolder when it runs below the project's top."""
        if not isinstance(item, Session):
            return item.icon, [], Path(item.path).name
        path = item.path
        agent = item.agent
        if key is None:
            icon, classes, _tip = self._mark_info(path)
            classes = [c for c in classes if c != "folder-mark"]
            label = Path(path).name if path else self._root_name()
        else:
            icon, classes = "utilities-terminal-symbolic", []
            label = path[len(key):].lstrip("/") if key else path
            if item.child is not None:
                label = ""      # it stands beside its opener, in the same folder
        if agent:
            icon, classes = AGENT_ICONS[agent], []
        return icon, classes, label

    def _tip(self, item) -> str:
        tip = self.win.display_path(item.path)
        agent = item.agent if isinstance(item, Session) else None
        if agent and item.child is not None:
            opener = item.opener.agent if item.opener else None
            lines = [_("{agent}, opened by {opener}").format(
                agent=AGENT_NAMES[agent], opener=AGENT_NAMES.get(opener, _("Terminal"))),
                _("Working") if item.running else _("Finished")]
            if item.child.title:
                lines.insert(1, short(item.child.title, 100))
            return "\n".join(lines)
        if agent:
            tip += "\n" + _("{program} is running").format(program=AGENT_NAMES[agent])
        return tip

    # ---- folded groups (D109) -------------------------------------------

    def _folded(self, key: str, unit: list, current, open_paths: list[str]) -> Gtk.Widget:
        """A group folded into one tab (maintainer): the project, then the
        member shown on clicking, which is the one on screen or else the
        last used; the arrow beside it lists the members to pick another.
        A double-click unfolds it."""
        shown = current if current in unit else max(unit, key=self._last_used)
        mark, mark_classes, _tip = self._mark_info(key)
        icon, classes, label = self._look(shown, key, open_paths)
        content = Gtk.Box(spacing=6)
        content.append(Gtk.Image(icon_name=mark, css_classes=[c for c in mark_classes if c != "folder-mark"]))
        content.append(tab_label(Path(key).name if key else self._root_name(), 20))
        content.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        content.append(Gtk.Image(icon_name=icon, css_classes=classes))
        content.append(tab_label(label, 16))
        classes = ["termtab", "termgroup", "folded"] + (["current"] if current in unit else [])
        tab = Gtk.Box(css_classes=classes)
        btn = Gtk.Button(child=content, css_classes=["flat"],
                         tooltip_text=self._tip(shown) + "\n" + _("Double-click to unfold the group"))
        btn.connect("clicked", lambda *_a: self._pick(shown))
        self._on_double_click(btn, ("unfold", key), lambda: self._expand(key))
        tab.append(btn)
        tab.append(self._members_button(key, unit, shown, open_paths))
        self._group_menu(tab, key)
        self._drag_source(btn, unit[0], whole=True)
        self._drop_target(tab)
        return tab

    def _members_button(self, key: str, unit: list, shown, open_paths: list[str]) -> Gtk.Widget:
        menu = Gio.Menu()
        for item in unit:
            icon, _classes, label = self._look(item, key, open_paths)
            if isinstance(item, Session):
                agent = item.agent
                if item.child is not None:
                    label = "↳ " + short(item.child.title, 40)
                    icon = AGENT_ICONS[agent]
                label = " ".join(x for x in (AGENT_NAMES[agent] if agent else _("Terminal"), label) if x)
            entry = Gio.MenuItem.new(label, None)
            entry.set_action_and_target_value("tabs.show", GLib.Variant("i", self.order.index(item)))
            entry.set_icon(Gio.ThemedIcon.new(icon))
            menu.append_item(entry)
        arrow = Gtk.MenuButton(icon_name="pan-down-symbolic", menu_model=menu, valign=Gtk.Align.CENTER,
                               css_classes=["flat", "circular", "termtab-close"],
                               tooltip_text=_("Show a tab of this group"))
        # The radio mark belongs to this group's shown tab; the action is
        # shared by every folded group, so it is set as the list opens.
        index = self.order.index(shown) if shown in self.order else -1
        arrow.get_popover().connect("show", lambda *_a: self.show_action.set_state(GLib.Variant("i", index)))
        self._hold_row(arrow.get_popover())
        return arrow

    def _hold_row(self, popover: Gtk.Popover) -> None:
        """Keep the tab row as it is while *popover* is open; catch up after."""
        self._row_popovers.append(popover)
        popover.connect("closed", self._row_popover_closed)

    def _row_popover_closed(self, _popover) -> None:
        if self._row_stale:
            self._row_stale = False
            GLib.idle_add(lambda: self._fill_tabs() and False)

    def _on_double_click(self, widget: Gtk.Widget, token: tuple, fn) -> None:
        """*fn* on a double-click of what *token* names. The first click
        shows a tab and so rebuilds the tab row: the second press lands on
        a new widget whose gesture counts it as a single click (found by
        the maintainer). So presses are matched by *token*, not by widget,
        within the desktop's double-click time."""
        click = Gtk.GestureClick(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        click.connect("pressed", lambda _g, n, _x, _y: self._pressed(token, n, fn))
        widget.add_controller(click)

    def _pressed(self, token: tuple, n: int, fn) -> None:
        now = GLib.get_monotonic_time() // 1000
        limit = Gtk.Settings.get_default().get_property("gtk-double-click-time")
        if double_click(self._last_press, token, n, now, limit):
            self._last_press = None
            # After the click itself: it rebuilds the row, this widget included.
            GLib.idle_add(lambda: fn() and False)
        else:
            self._last_press = (token, now)

    def _group_menu(self, widget: Gtk.Widget, key: str) -> None:
        """Right-click on a group, open or folded: Close Group (maintainer)."""
        click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
        click.connect("pressed", self._open_group_menu, widget, key)
        widget.add_controller(click)

    def _open_group_menu(self, gesture, _n, x, y, widget, key) -> None:
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        menu = Gio.Menu()
        item = Gio.MenuItem.new(_("Close Group"), None)
        item.set_action_and_target_value("tabs.close-group", GLib.Variant("s", key))
        menu.append_item(item)
        popover = Gtk.PopoverMenu.new_from_model(menu)
        popover.set_has_arrow(False)
        popover.set_parent(widget)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        popover.set_pointing_to(rect)
        popover.connect("closed", lambda p: GLib.idle_add(lambda: p.unparent() and False))
        self._hold_row(popover)
        popover.popup()

    def _close_group(self, key: str) -> None:
        """Every tab of the project, with the usual care: one question if a
        program still runs in any of its terminals, then each unsaved file
        asks as its own close does."""
        unit = [i for i in self.order if self._group(i) == key]
        sessions = [i for i in unit if isinstance(i, Session)]
        files = [i for i in unit if not isinstance(i, Session)]

        def files_next():
            if files:
                tab = files.pop(0)
                tab.before_close(lambda: (self.close_file(tab), files_next()))

        def proceed(*_a):
            for session in sessions:
                self._end(session)
            files_next()

        busy = [s for s in sessions if self._busy(s)]
        if not busy:
            proceed()
            return
        dialogs.confirm(self.win, _("Close this group?"),
                        _("A program is still running in {count} of its terminals ({path}). Closing "
                          "the group ends them.").format(count=len(busy), path=self.win.display_path(key)),
                        [("close", _("Close"), "destructive")], proceed)

    def _collapse(self, key: str) -> None:
        self.collapsed.add(key)
        self._fill_tabs()

    def _expand(self, key: str) -> None:
        self.collapsed.discard(key)
        self._fill_tabs()

    def _show_member(self, action, value) -> None:
        action.set_state(value)
        index = value.get_int32()
        if 0 <= index < len(self.order):
            self._pick(self.order[index])

    def _pick(self, item) -> None:
        if isinstance(item, Session):
            self._switch(item)
        else:
            self.show_file(item)

    def _touch(self, item) -> None:
        if item in self.used:
            self.used.remove(item)
        self.used.append(item)

    def _forget(self, item) -> None:
        for seq in (self.order, self.used):
            if item in seq:
                seq.remove(item)

    def _last_used(self, item) -> int:
        return self.used.index(item) if item in self.used else -1

    # ---- dragging tabs (D109) -------------------------------------------

    def _drag_source(self, handle: Gtk.Widget, item, whole: bool = False) -> None:
        """*handle* drags *item*, or with *whole* its group."""
        source = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
        source.connect("prepare", self._drag_prepare, item, whole)
        source.connect("drag-begin", self._drag_begin)
        source.connect("drag-end", self._drag_end)
        handle.add_controller(source)

    def _drop_target(self, area: Gtk.Widget) -> None:
        """A drop on *area*; what it means is looked up in `_ctx` at the
        time, as file tabs keep their widget while their group changes."""
        target = Gtk.DropTarget.new(TabRef, Gdk.DragAction.MOVE)
        target.connect("motion", self._drag_motion, area)
        target.connect("leave", lambda *_a: self._drop_mark(None, None))
        target.connect("drop", self._dropped_tab, area)
        area.add_controller(target)

    def _drag_prepare(self, _source, _x, _y, item, whole):
        self.drag_ref = TabRef(item, whole)
        return Gdk.ContentProvider.new_for_value(self.drag_ref)

    def _drag_begin(self, source, _drag) -> None:
        self.dragging = True
        ref, widget = self.drag_ref, source.get_widget()
        # The picture under the pointer is what moves: the group or the tab.
        shown = widget.get_parent() or widget
        if ref is not None and ref.whole:
            shown = next((w for w, c in self._ctx.items() if c[0] is ref.item and c[1] is w), shown)
        source.set_icon(Gtk.WidgetPaintable.new(shown), 0, 0)

    def _drag_end(self, *_a) -> None:
        self.dragging = False
        self.drag_ref = None
        self._drop_mark(None, None)
        GLib.idle_add(lambda: self._fill_tabs() and False)

    def _drop_plan(self, area: Gtk.Widget, x: float, y: float):
        """Where the dragged tab would land over *area*: (widget to mark,
        tab to drop on, after it, whole group), or None where it cannot go.
        A group's tab stays in its group and marks only its siblings; a
        group or a lone tab marks only groups and lone tabs (maintainer)."""
        ref, ctx = self.drag_ref, self._ctx.get(area)
        if ref is None or ctx is None:
            return None
        item, unit_area, member = ctx
        src_unit = self._unit_of.get(ref.item, [ref.item])
        if ref.whole or len(src_unit) == 1:
            if item in src_unit:
                return None
            if unit_area is not area:
                ok, point = area.compute_point(unit_area, Graphene.Point().init(x, y))
                if not ok:
                    return None
                x = point.x
            return unit_area, item, x > unit_area.get_width() / 2, True
        if not member or item is ref.item or item not in src_unit:
            return None
        return area, item, x > area.get_width() / 2, False

    def _drag_motion(self, _target, x, y, area):
        plan = self._drop_plan(area, x, y)
        if plan is None:
            self._drop_mark(None, None)
            return 0
        self._drop_mark(plan[0], plan[2])
        return Gdk.DragAction.MOVE

    def _drop_mark(self, widget: Gtk.Widget | None, after: bool | None) -> None:
        """One mark at a time: the edge where the tab would land."""
        if self._marked is not None:
            self._marked.remove_css_class("drop-before")
            self._marked.remove_css_class("drop-after")
        self._marked = widget
        if widget is not None:
            widget.add_css_class("drop-after" if after else "drop-before")

    def _dropped_tab(self, _target, ref, x, y, area) -> bool:
        plan = self._drop_plan(area, x, y)
        self._drop_mark(None, None)
        if not isinstance(ref, TabRef) or plan is None:
            return False
        _widget, dst, after, whole = plan
        keys = {item: self._group(item) for item in self.order}
        self.order = move_tab(self.order, keys.get, ref.item, dst, after, whole_src=whole)
        # Rebuilt once the drag has ended: its source widget is in the row.
        return True

    def _busy(self, session: Session) -> bool:
        """A program other than the shell runs in the foreground."""
        term, pid = self.terms.get(session), self.pids.get(session)
        pty = term.get_pty() if term is not None else None
        if pty is None or pid is None:
            return False
        try:
            return os.tcgetpgrp(pty.get_fd()) != pid
        except OSError:
            return False

    def _ask_close(self, session: Session) -> None:
        if not self._busy(session):
            self._end(session)
            return
        dialogs.confirm(self.win, _("Close this terminal?"),
                        _("A program is still running in it ({path}). Closing the terminal "
                          "ends the program.").format(path=self.win.display_path(session.path)),
                        [("close", _("Close"), "destructive")], lambda _r: self._end(session))

    def _end(self, session: Session) -> None:
        active = self._selected(self.current) is session
        self._close(session)
        if active:
            self._show(session.path, focus=True)

    def _mark(self, path: str) -> None:
        icon, classes, tip = self._mark_info(path)
        self.kind.set_from_icon_name(icon)
        self.kind.set_css_classes(classes)
        self.kind.set_tooltip_text(tip)
        self.kind.set_visible(True)
        self._fill_badges(self.win.badges_for(path))

    def _mark_info(self, path: str) -> tuple[str, list[str], str]:
        """The same mark as the folder list (D61): a tree repo coloured by
        its state, a git repo outside the tree and a plain folder plain."""
        ws = self.win.ws
        entry = ws.tree.entry_containing(path) if path else None
        st = None
        if entry is not None:
            st = self.win.statuses.get(entry.path)
            downloaded = st is not None or ws.downloaded(entry)
            style, tip = labels.repo_mark(downloaded, st)
            icon, classes = labels.REPO_ICON, ["folder-mark", "repo-mark", style]
        elif browse.git_folder(ws.root, path):
            icon, classes, tip = labels.REPO_ICON, ["folder-mark"], _("Git repo, not in the tree")
        else:
            icon, classes, tip = "folder-symbolic", ["folder-mark"], _("Folder")
        return icon, classes, tip

    def _fill_badges(self, badges: list[tuple[str, str, str]]) -> None:
        box = self.badges
        while (child := box.get_first_child()) is not None:
            box.remove(child)
        for kind, text, tip in badges:
            box.append(Gtk.Label(label=text, css_classes=["caption", "signal", kind],
                                 tooltip_text=tip or None))
        box.set_visible(bool(badges))

    # ---- sessions opened by agents (D119) --------------------------------

    def _sessions(self) -> list[Session]:
        return [i for i in self.order if isinstance(i, Session)]

    def _scan_agents(self) -> list[agents.Child]:
        # In a thread: a copy, as the panel may change the list meanwhile.
        return self.win.ws.opened_agents([s.mark for s in list(self.terms) if s.child is None])

    def _agents_found(self, found: list[agents.Child]) -> None:
        changed = False
        for child in sorted(found, key=lambda c: c.started):
            if child.id in self.kids:
                known = self.kids[child.id]
                if known is not None and child.title and not known.child.title:
                    known.child = child
                    changed = True
                continue
            tabs = [agents.Tab(s.mark, s.agent, str(self.win.ws.root / s.path))
                    for s in self._sessions() if s.child is None]
            by = agents.opener(child, [s.child for s in self.kids.values() if s], tabs, agents.session_folder)
            opener = self.kids.get(by) or next((s for s in self._sessions() if s.mark == by), None)
            if opener is None:
                continue        # its terminal was closed meanwhile
            session = Session(opener.path, self._free_number(opener.path), child=child, opener=opener,
                              running=True)
            self.kids[child.id] = session
            self.order.append(session)
            when_gone(child.pid, lambda s=session: self._agent_ended(s))
            changed = True
        if changed:
            self._fill_tabs()

    def _agent_ended(self, session: Session) -> None:
        session.running = False
        if session in self.order:
            self._fill_tabs()

    def _free_number(self, path: str) -> int:
        taken = [*self.terms, *filter(None, self.kids.values())]
        return 1 + max((s.number for s in taken if s.path == path), default=0)

    def _view(self, session: Session) -> bool:
        """Start what shows an opened session: its record as it grows while
        it runs, the agent's own screen once it has finished."""
        child = session.child
        session.command = None if session.running else agents.resume_command(child.agent, child.id, child.cwd)
        return self._start(session) is not None

    @staticmethod
    def _argv(session: Session) -> list[str]:
        if session.child is None or session.command:
            return [user_shell()]
        child = session.child
        # Not `-m`: the package is on no search path when installed as .deb.
        code = ("import sys; sys.path.insert(0, sys.argv.pop(1)); from arboretum.gui import follow; "
                "sys.exit(follow.main(sys.argv[1:]))")
        return [sys.executable, "-c", code, str(Path(agents.__file__).resolve().parents[1]),
                child.agent, child.log, child.id, str(child.pid), AGENT_NAMES[child.agent]]

    @staticmethod
    def _page(session: Session) -> str:
        return f"t:{session.number}:{session.path}"

    def _start(self, session: Session):
        try:
            cwd = disk.safe_path(self.win.ws.root, session.path)
        except disk.UnsafePath as exc:
            self.win.show_error(exc)
            return None
        if not cwd.is_dir():
            self.stack.set_visible_child_name("none")
            return None
        term = Vte.Terminal(vexpand=True, hexpand=True, scrollback_lines=SCROLLBACK)
        term.set_context_menu_model(self.menu)
        self._colour(term)
        keys = Gtk.ShortcutController()
        for trigger, fn in (("<Control><Shift>c", self.copy), ("<Control><Shift>v", self.paste)):
            keys.add_shortcut(Gtk.Shortcut(trigger=Gtk.ShortcutTrigger.parse_string(trigger),
                                           action=Gtk.CallbackAction.new(lambda *_a, fn=fn: fn() or True)))
        term.add_controller(keys)
        # Files dropped from the file manager (or text from anywhere) are
        # typed in, as in GNOME Terminal; VTE does not do it by itself (D68).
        drop = Gtk.DropTarget(actions=Gdk.DragAction.COPY)
        drop.set_gtypes([Gdk.FileList, GObject.TYPE_STRING])
        drop.connect("drop", self._dropped, term)
        term.add_controller(drop)
        term.connect("child-exited", self._exited, session)
        if session.child is None:
            term.connect(f"termprop-changed::{Vte.TERMPROP_XTERM_TITLE}", self._titled, session)
        box = Gtk.ScrolledWindow(child=term, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.stack.add_named(box, self._page(session))
        self.terms[session] = term
        self.recent.append(session)
        if session not in self.order:
            self.order.append(session)
        self._touch(session)
        self.watch.set_on(True)
        # The app's own environment, as any terminal: the git token the app
        # uses (D40) lives only in the env of git processes it starts itself.
        term.spawn_async(Vte.PtyFlags.DEFAULT, str(cwd), self._argv(session),
                         [f"{agents.MARK}={session.mark}"],
                         GLib.SpawnFlags.DEFAULT, None, None, -1, None, self._spawned, session)
        return term

    @staticmethod
    def _dropped(_target, value, _x, _y, term) -> bool:
        if isinstance(value, Gdk.FileList):
            text = drop_text([f.get_path() or f.get_uri() for f in value.get_files()])
        elif isinstance(value, str):
            text = value
        else:
            return False
        if not text:
            return False
        # As a paste (bracketed when the program asks), not as typed keys.
        term.paste_text(text)
        term.grab_focus()
        return True

    def _spawned(self, _term, pid, error, session) -> None:
        if session not in self.terms:
            if error is None:
                hang_up(pid, None)
            return
        if error is None:
            self.pids[session] = pid
            if session.command:
                self._type_when_ready(self.terms[session], session.command)
        else:
            self._finish(session, error)

    @staticmethod
    def _type_when_ready(term, command: str) -> None:
        """Type *command* once the shell shows something (its prompt): typed
        earlier, the tty echoes it before the prompt and the line shows
        twice."""
        def ready(*_a):
            term.disconnect(handler)
            term.feed_child((command + "\n").encode())
        handler = term.connect("contents-changed", ready)

    def _exited(self, _term, status, session) -> None:
        self.pids.pop(session, None)
        # Read before `_finish` leaves the session for another one.
        watched = (session.child is not None and session.command is None and
                   self._selected(self.current) is session and self.active_file is None)
        self._finish(session)
        if watched and os.waitstatus_to_exitcode(status) == follow.CONTINUE:
            session.running = False
            self._switch(session)

    def _finish(self, session: Session, error=None) -> None:
        active = self._selected(self.current) is session
        # An opened agent's tab stays: a click shows the session again.
        self._close(session, keep=session.child is not None)
        if active and self._selected(self.current) is None:
            self.ended.set_title(_("The terminal could not start") if error else _("Terminal closed"))
            self.ended.set_description(str(error) if error else self.win.display_path(session.path))
            self.stack.set_visible_child_name("ended")
        else:
            if active:
                self._show(session.path, focus=True)
            if error:
                self.win.show_error(error)

    def _close(self, session: Session, keep: bool = False) -> None:
        """Remove the terminal and end its shell. Dropping the widget alone
        left the shell running unseen (found with D70), so it is hung up as
        closing a terminal window does."""
        term = self.terms.pop(session, None)
        pid = self.pids.pop(session, None)
        if term is None and session not in self.order:
            return
        if session in self.recent:
            self.recent.remove(session)
        if not keep:
            self._forget(session)
            if session.child is not None:
                self.kids[session.child.id] = None
        if not any(s.child is None for s in self.terms):
            self.watch.set_on(False)
        if term is None:
            self._fill_tabs()
            return
        if pid is not None:
            hang_up(pid, term.get_pty())
        page = self.stack.get_child_by_name(self._page(session))
        if page is not None:
            self.stack.remove(page)
        self._fill_tabs()

    def _visible(self):
        return self.terms.get(self._selected(self.current))

    def copy(self) -> None:
        if (t := self._visible()) is not None and t.get_has_selection():
            t.copy_clipboard_format(Vte.Format.TEXT)

    def paste(self) -> None:
        if (t := self._visible()) is not None:
            t.paste_clipboard()

    @staticmethod
    def _colour(term) -> None:
        # VTE's own palette has a dark blue that cannot be read on a dark
        # background (the prompt's folder); GNOME's palette, light and dark.
        dark = Adw.StyleManager.get_default().get_dark()
        term.set_colors(_rgba("#deddda" if dark else "#241f31"),
                        _rgba("#1e1e1e" if dark else "#ffffff"),
                        [_rgba(c) for c in (PALETTE_DARK if dark else PALETTE_LIGHT)])


def _rgba(spec: str) -> Gdk.RGBA:
    c = Gdk.RGBA()
    c.parse(spec)
    return c


PALETTE_DARK = ("#241f31", "#ed333b", "#57e389", "#f8e45c", "#62a0ea", "#c061cb", "#4fd2fd", "#c0bfbc",
                "#5e5c64", "#f66151", "#8ff0a4", "#f9f06b", "#99c1f1", "#dc8add", "#93ddf9", "#f6f5f4")
PALETTE_LIGHT = ("#241f31", "#c01c28", "#26a269", "#a2734c", "#1a5fb4", "#813d9c", "#0e7c86", "#c0bfbc",
                 "#5e5c64", "#e01b24", "#2ec27e", "#c88800", "#1c71d8", "#9141ac", "#1e8f8c", "#f6f5f4")
