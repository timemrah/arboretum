"""Main window: a file manager over the root (D21, D22) with the repos panel
(D23) and per-folder sync actions (D24)."""

from __future__ import annotations

import os
import shutil
import sys
import threading
import time
import traceback
from pathlib import Path

import gi

gi.require_version("Graphene", "1.0")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Graphene, Gtk, Pango  # noqa: E402

from arboretum import autostart, browse, config, disk, engine, paths, progress, system  # noqa: E402
from arboretum.browse import Item, Kind  # noqa: E402
from arboretum.disk import DiskState  # noqa: E402
from arboretum.gui import dialogs, labels, terminal  # noqa: E402
from arboretum.gui.agentlist import AgentList  # noqa: E402
from arboretum.gui.i18n import _, ngettext  # noqa: E402
from arboretum.gui.quota import FRESH_SECONDS, QuotaPanel  # noqa: E402
from arboretum.gui.repos import ReposPanel  # noqa: E402
from arboretum.levels import Level  # noqa: E402
from arboretum.syncrules import Mode, due, overview, signals, tally  # noqa: E402
from arboretum.trash import TrashError  # noqa: E402
from arboretum.tree import Tree  # noqa: E402
from arboretum.workspace import (  # noqa: E402
    NeedsConfirmation,
    OpError,
    Workspace,
    check_root,
    suggest_repo_name,
    valid_repo_name,
)

CONFIRM_GET_ABOVE = 5


# Between the list area's sections (Favorites, On This Computer, Not
# Downloaded): 18 px read as too tight (maintainer, D85).
SECTION_GAP = 30


def _padded(widget: Gtk.Widget, top: int = 0, bottom: int = 0) -> Gtk.Widget:
    widget.set_margin_start(12)
    widget.set_margin_end(12)
    widget.set_margin_top(top)
    widget.set_margin_bottom(bottom)
    return widget


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application):
        super().__init__(application=app, title="Arboretum", default_width=1100, default_height=740)
        self.ws = Workspace.load()
        self.cwd = ""
        self.busy = False
        self.items: dict[str, Item] = {}
        self.rows: dict[str, Adw.ActionRow] = {}
        self._token = 0
        self._timer = 0
        self._last_check: float | None = None     # monotonic; None: not yet in this run
        self._last_sync: float | None = None
        self._switching_panel = False
        self._placing = False
        self._unselecting = False
        self._ui = config.load_ui()
        self.agents: AgentList | None = None
        self._ui_timer = 0
        self._told_background = False
        self._crumb_repo = None
        self.statuses: dict = {}              # path -> RepoStatus of every downloaded repo
        self._overview = None
        self._incoming_seen: set[str] = set()
        self._notified: set[tuple[str, str]] = set()
        self.connect("close-request", self._on_close)
        self.connect("notify::is-active", self._on_active)
        self._build()
        self._actions(app)
        if self.ws.cfg.root:
            self.show_browser()
        else:
            self.stack.set_visible_child_name("welcome")
        self._debug_hooks()
        if shutil.which("git") is None or os.environ.get("ARBORETUM_NO_GIT"):
            # Once shown: a dialog given an unmapped window floats on its own.
            self._git_note = self.connect("map", lambda *_a: GLib.idle_add(self._tell_git_missing))

    def _tell_git_missing(self) -> bool:
        """Nothing can be downloaded or synced without git. On Linux the
        package depends on it; on Windows it is a separate install (D89)."""
        if sys.platform == "win32":
            body = _("Arboretum uses git to download and sync your repositories. Install Git for "
                     "Windows, then start Arboretum again.")
            url = "https://git-scm.com/downloads/win"
        else:
            body = _("Arboretum uses git to download and sync your repositories. Install git, then "
                     "start Arboretum again.")
            url = "https://git-scm.com/downloads"
        d = Adw.AlertDialog(heading=_("Git is not installed"), body=body)
        d.add_response("close", _("Close"))
        d.add_response("download", _("Download Git"))
        d.set_response_appearance("download", Adw.ResponseAppearance.SUGGESTED)
        d.set_default_response("download")
        d.set_close_response("close")
        d.connect("response", lambda _d, r: r == "download" and Gtk.UriLauncher.new(url).launch(
            self, None, None))
        d.present(self)
        self.disconnect(self._git_note)
        return GLib.SOURCE_REMOVE

    # ---- layout --------------------------------------------------------

    def _build(self) -> None:
        self.toasts = Adw.ToastOverlay()
        self.set_content(self.toasts)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, vexpand=True)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.append(self.stack)
        outer.append(self._build_status())
        self.toasts.set_child(outer)
        self.stack.add_named(self._build_welcome(), "welcome")
        # One place on the right, two panels: the repos or a terminal, never
        # both (maintainer, D49). Its width is dragged by hand (D52), so a
        # Gtk.Paned and not Adw.OverlaySplitView, which has no handle.
        self.repos = ReposPanel(self)
        self.term = terminal.TerminalPanel(self) if terminal.AVAILABLE else None
        self.side = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE, visible=False,
                              width_request=280)
        self.side.add_named(self.repos.view, "repos")
        if self.term is not None:
            self.side.add_named(self.term.view, "terminal")
        self.paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, wide_handle=True,
                               resize_start_child=True, shrink_start_child=False,
                               resize_end_child=False, shrink_end_child=False)
        self.paned.set_start_child(self._build_browser())
        self.paned.set_end_child(self.side)
        self.paned.connect("notify::position", self._panel_dragged)
        self.stack.add_named(self.paned, "main")

    def _build_status(self) -> Gtk.Widget:
        """Bottom bar of a running task: what it is, what it is doing now, how
        far it got (D47). The maintainer saw only a spinner and could not tell."""
        bar = Gtk.Box(spacing=12, css_classes=["taskbar"])
        self.status_title = Gtk.Label(css_classes=["heading"], xalign=0)
        self.status_detail = Gtk.Label(css_classes=["dim-label"], xalign=0, hexpand=True,
                                       ellipsize=Pango.EllipsizeMode.MIDDLE)
        self.status_bar = Gtk.ProgressBar(valign=Gtk.Align.CENTER, width_request=240, pulse_step=0.08)
        self.status_pct = Gtk.Label(css_classes=["numeric"], width_chars=5, xalign=1)
        # Stop (D56): the maintainer wanted to stop a mass download and could not.
        self.stop_btn = Gtk.Button(label=_("Stop"), valign=Gtk.Align.CENTER, visible=False,
                                   tooltip_text=_("Stop after the step running now; half-done "
                                                  "downloads are cleaned up"))
        self.stop_btn.connect("clicked", lambda *_a: self.stop_task())
        for w in (Adw.Spinner(), self.status_title, self.status_detail, self.status_bar, self.status_pct,
                  self.stop_btn):
            bar.append(w)
        self._cancel: progress.Cancel | None = None
        self.status = Gtk.Revealer(child=bar, reveal_child=False,
                                   transition_type=Gtk.RevealerTransitionType.SLIDE_UP)
        self._status_timer = 0
        self._pulse_timer = 0
        self._progress_lock = threading.Lock()
        self._progress_next = None
        self._progress_queued = False
        return self.status

    def report(self, p) -> None:
        """Progress from a worker thread; shown at most ten times a second."""
        with self._progress_lock:
            self._progress_next = p
            if self._progress_queued:
                return
            self._progress_queued = True
        GLib.timeout_add(100, self._flush_progress)

    def _flush_progress(self) -> bool:
        with self._progress_lock:
            p, self._progress_next, self._progress_queued = self._progress_next, None, False
        if self.busy and p is not None:
            text, fraction = labels.progress_text(p, self.status_title.get_text())
            self.status_detail.set_text(text)
            self._set_fraction(fraction)
        return GLib.SOURCE_REMOVE

    def _set_fraction(self, fraction: float | None) -> None:
        if fraction is None:
            self.status_pct.set_text("")
            if not self._pulse_timer:
                self._pulse_timer = GLib.timeout_add(120, self._pulse)
            return
        if self._pulse_timer:
            GLib.source_remove(self._pulse_timer)
            self._pulse_timer = 0
        self.status_bar.set_fraction(fraction)
        self.status_pct.set_text(_("{n}%").format(n=round(fraction * 100)))

    def _pulse(self) -> bool:
        self.status_bar.pulse()
        return GLib.SOURCE_CONTINUE

    def _show_status(self) -> bool:
        if self._status_timer:
            GLib.source_remove(self._status_timer)
        self._status_timer = 0
        self.status.set_reveal_child(True)
        return GLib.SOURCE_REMOVE

    def _hide_status(self) -> None:
        for attr in ("_status_timer", "_pulse_timer"):
            if getattr(self, attr):
                GLib.source_remove(getattr(self, attr))
                setattr(self, attr, 0)
        self.status.set_reveal_child(False)

    def _main_menu(self) -> Gio.Menu:
        menu = Gio.Menu()
        # Get All for the open folder: rarely used, so out of the folder bar
        # and into the menu (maintainer, D80). Placeholders still get the
        # empty page's Get button and the row menus' Get / Get All.
        here = Gio.Menu()
        here.append(_("Get All Here"), "win.get-folder")
        menu.append_section(None, here)
        # Refresh (F5), Check Remotes (header popover) and Open in Files
        # (address row) left the menu at the maintainer's word (2026-12-10).
        tree = Gio.Menu()
        tree.append(_("Change Projects Folder…"), "win.change-root")
        tree.append(_("Import Tree File…"), "win.import")
        tree.append(_("Export Tree File…"), "win.export")
        tree.append(_("Log In to GitHub…"), "win.login")
        menu.append_section(None, tree)
        app = Gio.Menu()
        app.append(_("Schedule…"), "win.schedule")
        app.append(_("Start at Login"), "win.autostart")
        menu.append_section(None, app)
        about = Gio.Menu()
        about.append(_("About Arboretum"), "app.about")
        about.append(_("Quit"), "app.quit")
        menu.append_section(None, about)
        return menu

    def _build_welcome(self) -> Gtk.Widget:
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        about = Gio.Menu()
        about.append(_("About Arboretum"), "app.about")
        # At the left, where the main window keeps its menu (D52).
        header.pack_start(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=about,
                                         tooltip_text=_("Main Menu")))
        view.add_top_bar(header)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, halign=Gtk.Align.CENTER)
        choose = Gtk.Button(label=_("Choose Projects Folder…"), css_classes=["pill", "suggested-action"])
        choose.connect("clicked", self.on_choose_root)
        open_file = Gtk.Button(label=_("Open a Tree File…"), css_classes=["pill"],
                               action_name="win.import")
        box.append(choose)
        box.append(open_file)
        view.set_content(Adw.StatusPage(
            icon_name="folder-symbolic", title=_("Where are your projects?"), child=box,
            description=_("Choose the folder that holds your projects, for example Projects in your "
                          "home folder. Arboretum adds the folders and git repos in it to the tree. "
                          "Nothing is moved or deleted.\n\nComing from another computer? Open the "
                          "tree file you brought.")))
        return view

    def _build_browser(self) -> Gtk.Widget:
        view = Adw.ToolbarView()
        header = self.main_header = Adw.HeaderBar()
        # Main menu first on the left, New Folder in the address row (D52, D76).
        self.menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=self._main_menu(),
                                       primary=True, tooltip_text=_("Main Menu"))
        header.pack_start(self.menu_btn)
        header.pack_start(self._build_favorites())
        # Folders or agents on the left (maintainer, D120).
        self.agents_btn = Gtk.ToggleButton(icon_name="arboretum-agents-symbolic",
                                           visible=self.term is not None,
                                           tooltip_text=_("Show open agents by folder"))
        self.agents_btn.connect("toggled", self._agents_toggled)
        header.pack_start(self.agents_btn)
        # Icons only; the repos icon used to look like the main menu's (D52).
        self.repos_btn = Gtk.ToggleButton(icon_name="view-app-grid-symbolic",
                                          tooltip_text=_("Your GitHub repos"))
        if self.term is not None:
            self.term_btn = Gtk.ToggleButton(icon_name="utilities-terminal-symbolic",
                                             tooltip_text=_("A terminal in the selected repo"))
            self._panel_btns = {"repos": self.repos_btn, "terminal": self.term_btn}
        else:
            # No VTE (Windows): the same button opens the system's terminal
            # in the same folder the panel would have shown (D90).
            self.term_btn = Gtk.Button(icon_name="utilities-terminal-symbolic",
                                       tooltip_text=_("Open a terminal in the selected folder"),
                                       visible=sys.platform == "win32")
            self.term_btn.connect("clicked", lambda *_a: self._open_outside_terminal())
            self._panel_btns = {"repos": self.repos_btn}
        for name, btn in self._panel_btns.items():
            btn.connect("toggled", self._panel_toggled, name)
        header.pack_end(self.repos_btn)
        header.pack_end(self.term_btn)
        header.set_title_widget(self._build_overview())
        view.add_top_bar(header)

        # Address row: the maintainer missed the path when it sat in the header
        # looking like a window title, so it gets a row of its own that stays
        # put while the list scrolls.
        self.address = Gtk.Box(spacing=2, valign=Gtk.Align.CENTER)
        self.address_scroll = Gtk.ScrolledWindow(
            child=self.address, hexpand=True, propagate_natural_height=True,
            hscrollbar_policy=Gtk.PolicyType.EXTERNAL, vscrollbar_policy=Gtk.PolicyType.NEVER)
        # A location field, framed so it does not read as one more row of
        # buttons (D78), and neutral: colour is for repo states only (D79).
        frame = Gtk.Box(spacing=2, css_classes=["addressbar"])
        frame.append(Gtk.Button(icon_name="go-up-symbolic", tooltip_text=_("Parent Folder"),
                                action_name="win.go-up", css_classes=["flat"]))
        frame.append(self.address_scroll)
        # New Folder and the open folder in the file manager, at the row's
        # right end: both act on the folder the row shows (maintainer, D76).
        # Star or unstar the open folder; in the address row since the
        # drop-down that held this button is gone (D78).
        self.fav_here_btn = Gtk.Button(icon_name="non-starred-symbolic", action_name="win.favorite-here",
                                       css_classes=["flat"])
        frame.append(self.fav_here_btn)
        frame.append(Gtk.Button(icon_name="folder-new-symbolic", tooltip_text=_("New Folder"),
                                action_name="win.new-folder", css_classes=["flat"]))
        frame.append(Gtk.Button(icon_name="folder-open-symbolic", tooltip_text=_("Open in Files"),
                                action_name="win.open-here", css_classes=["flat"]))
        # Full width at any window size (maintainer, D52): no clamp.
        view.add_top_bar(_padded(frame, top=6))

        # In a box of its own: the bar shows and hides itself with the folder.
        folder_bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        folder_bar.append(self._build_folder_bar())
        view.add_top_bar(folder_bar)
        # What is about the open folder goes with the folder list (D120).
        self.folder_parts = [frame, folder_bar, self.favorites_btn]

        # Repos on this computer in a list of their own above the rest (D52).
        self.lists: list[Gtk.ListBox] = []
        self.list_heads: list[Gtk.Label] = []
        self.lists_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.START)
        for i, title in enumerate((_("On This Computer"), _("Not Downloaded and Folders"))):
            head = Gtk.Label(label=title, xalign=0, css_classes=["heading"], margin_bottom=6,
                             margin_top=SECTION_GAP if i else 0)
            lb = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.SINGLE,
                             activate_on_single_click=False, valign=Gtk.Align.START)
            lb.connect("row-activated", self.on_row_activated)
            lb.connect("row-selected", self._row_selected)
            self.lists_box.append(head)
            self.lists_box.append(lb)
            self.list_heads.append(head)
            self.lists.append(lb)
        self.empty = Adw.StatusPage(icon_name="folder-symbolic", vexpand=True)
        self.empty_get = Gtk.Button(label=_("Get"), halign=Gtk.Align.CENTER,
                                    css_classes=["pill", "suggested-action"], action_name="win.get-here")
        self.empty.set_child(self.empty_get)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        # Favorites above the folder's own lists, in every folder (D81).
        box.append(self._build_fav_section())
        box.append(self.lists_box)
        box.append(self.empty)
        # 6 px from the folder bar: libadwaita's 3 under the
        # last top bar, and 3 (D82).
        self.list_scroll = Gtk.ScrolledWindow(child=_padded(box, top=3, bottom=24), vexpand=True,
                                              hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.left = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE, vexpand=True)
        self.left.add_named(self.list_scroll, "folders")
        view.set_content(self.left)
        if self.term is not None:
            self.agents = AgentList(self, lambda: self.agents_btn.set_active(False))
            self.left.add_named(self.agents.view, "agents")
            self.agents_btn.set_active(self._ui.get("agents_shown") is True)
        # Below the list, so it stays put while the list scrolls (D113).
        self.quota = QuotaPanel(self.ws, self._ui.get("quota_folded") is True, self._quota_folded)
        view.add_bottom_bar(self.quota)
        return view

    def _quota_folded(self, folded: bool) -> None:
        self._ui["quota_folded"] = folded
        self._save_ui()

    # ---- the agents view (D120) -----------------------------------------

    def _agents_toggled(self, btn) -> None:
        on = btn.get_active()
        for part in self.folder_parts:
            part.set_visible(not on)
        self.left.set_visible_child_name("agents" if on else "folders")
        self.agents_changed()
        if self._ui.get("agents_shown", False) != on:
            self._ui["agents_shown"] = on
            self._save_ui()

    def agents_changed(self) -> None:
        """The terminal panel's tabs or what an agent says of itself changed."""
        if self.agents is not None and self.agents_btn.get_active() and self.ws.cfg.root:
            self.agents.fill()

    def show_agent(self, session) -> None:
        self.term_btn.set_active(True)
        self.term._pick(session)

    def _build_folder_bar(self) -> Gtk.Widget:
        # Wrap whole groups so the action stays next to its explanation.
        self.bar = Adw.WrapBox(child_spacing=12, line_spacing=6, wrap_policy=Adw.WrapPolicy.NATURAL)
        self.banner = Gtk.Box(visible=False, valign=Gtk.Align.CENTER, halign=Gtk.Align.START)
        self.banner_btn = Gtk.Button(css_classes=["suggested-action"])
        self.banner_btn.connect("clicked", lambda *_a: self._banner_clicked())
        self.banner_text = Gtk.Label(ellipsize=Pango.EllipsizeMode.END, xalign=0,
                                     max_width_chars=28, css_classes=["caption"])
        self.banner.append(self.banner_btn)
        self.banner.append(self.banner_text)
        self.bar.append(self.banner)
        self._banner_action = None

        self._filling_bar = False
        self._bar_choices = None
        self.level_dd = self._dropdown()
        settings = self.sync_settings = Gtk.Box(spacing=6, hexpand=True, halign=Gtk.Align.END,
                                                valign=Gtk.Align.CENTER)
        settings.append(self.level_dd)
        # A plain drop-down: every run is picked from the list (maintainer,
        # D54; a split button with a default click came first). Beside the
        # automatic setting, with an icon of its own (maintainer, D71).
        modes = Gio.Menu()
        for mode in labels.MODES:
            modes.append(labels.mode_name(mode), f"win.{mode.value}-here")
        self.sync_here_btn = Gtk.MenuButton(menu_model=modes, always_show_arrow=True,
                                            valign=Gtk.Align.CENTER,
                                            child=Adw.ButtonContent(icon_name=labels.SYNC_NOW_ICON,
                                                                    label=_("Sync Now")))
        settings.append(self.sync_here_btn)
        self.bar.append(settings)
        return _padded(self.bar, top=6)

    def _build_overview(self) -> Gtk.Widget:
        """Every downloaded repo at a glance, in the header so it shows in any
        folder, and Sync Now for all of them in the mode picked (maintainer,
        D65). The window title stands in until there is a downloaded repo."""
        box = Gtk.Box()
        self.overview_title = Adw.WindowTitle(title="Arboretum")
        content = Gtk.Box(spacing=6)
        self.overview_mark = Gtk.Image(icon_name=labels.REPO_ICON)
        self.overview_badges = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER)
        content.append(self.overview_mark)
        content.append(self.overview_badges)
        self.overview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                                    margin_top=6, margin_bottom=6, margin_start=6, margin_end=6,
                                    width_request=350)
        self.overview_pop = Gtk.Popover(child=self.overview_box, css_classes=["overview-pop"])
        self.overview_pop.connect("show", lambda *_a: self._fill_overview())
        self.overview_btn = Gtk.MenuButton(child=content, popover=self.overview_pop, visible=False,
                                           css_classes=["flat"], always_show_arrow=True,
                                           tooltip_text=_("All downloaded repos"))
        box.append(self.overview_title)
        box.append(self.overview_btn)
        return box

    def _build_favorites(self) -> Gtk.Widget:
        """The star beside the main menu shows or hides the favorites
        section; the choice is kept in ui.json (maintainer, D78, D81)."""
        self.favorites_btn = Gtk.ToggleButton(icon_name="starred-symbolic",
                                              tooltip_text=_("Show Favorites"),
                                              active=self._ui.get("favorites_shown", True))
        self.favorites_btn.connect("toggled", self._favorites_toggled)
        return self.favorites_btn

    def _build_fav_section(self) -> Gtk.Widget:
        """Favorites as rows like the folder's own, under a heading above
        them, the same in every folder; it slides open and shut (maintainer,
        D81, replacing D78's chips above the address row). One click opens
        a favorite: being there in one click is what they are for."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_bottom=SECTION_GAP)
        box.append(Gtk.Label(label=_("Favorites"), xalign=0, css_classes=["heading"], margin_bottom=6))
        self.fav_list = Gtk.ListBox(css_classes=["boxed-list", "fav-list"],
                                    selection_mode=Gtk.SelectionMode.NONE,
                                    activate_on_single_click=True, valign=Gtk.Align.START)
        self.fav_list.connect("row-activated", lambda _l, row: self._favorite_clicked(row.fav))
        box.append(self.fav_list)
        self.fav_rows: dict[str, Adw.ActionRow] = {}
        self.fav_revealer = Gtk.Revealer(child=box, reveal_child=False, transition_duration=250,
                                         transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)
        return self.fav_revealer

    def _favorites_toggled(self, btn) -> None:
        self._ui["favorites_shown"] = btn.get_active()
        self._save_ui()
        self._fill_favorites()
        self._update_heads()

    def _favorites_shown(self) -> bool:
        return self.fav_revealer.get_reveal_child()

    def _fill_favorites(self) -> None:
        favs = self.ws.favorites() if self.ws.cfg.root else []
        # Nothing starred: no section at all, not an empty one (maintainer, D78).
        shown = bool(favs) and self.favorites_btn.get_active()
        # Hiding keeps the rows, so they slide away instead of vanishing first.
        if shown:
            self.fav_list.remove_all()
            self.fav_rows = {}
            for i, fav in enumerate(favs):
                row = self._favorite_row(fav, i)
                self.fav_rows[fav.path] = row
                self.fav_list.append(row)
        self.fav_revealer.set_reveal_child(shown)

    def _favorite_row(self, fav, index: int) -> Gtk.Widget:
        path = fav.path
        item = self._item_at(path) if fav.present else None
        if item is not None:
            row = self._row(item, in_favorites=True)
            # Built again on each toggle: show the git status already read,
            # or the repo loses its colour and badges until the next refresh.
            if item.kind == Kind.REPO and path in self.statuses:
                self._color_mark(row.mark, self.statuses, path)
                self._fill_signals(row, labels.status_badges(self.statuses[path]))
        else:
            # A missing folder stays, dimmed, until the user unstars it: it
            # may be on another computer or come back (D77).
            row = Adw.ActionRow(title=paths.name(path), subtitle=_("Not on this computer"),
                                activatable=True, use_markup=False, css_classes=["missing"])
            row.add_prefix(Gtk.Image(icon_name="folder-symbolic"))
            menu = Gio.Menu()
            menu.append(_("Remove From Favorites"),
                        Gio.Action.print_detailed_name("win.favorite", GLib.Variant.new_string(path)))
            click = Gtk.GestureClick(button=3)
            click.connect("pressed", self._context_menu, row, menu)
            row.add_controller(click)
        row.fav = fav
        row.set_tooltip_text(path)
        if path == self.cwd:
            row.add_css_class("current")        # where you are (D79)
        drag = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
        drag.connect("prepare", lambda *_a: Gdk.ContentProvider.new_for_value(path))
        drag.connect("drag-begin", lambda src, _d: src.set_icon(Gtk.WidgetPaintable.new(row), 0, 0))
        row.add_controller(drag)
        drop = Gtk.DropTarget.new(GObject.TYPE_STRING, Gdk.DragAction.MOVE)
        drop.connect("drop", lambda _t, value, _x, _y: self.move_favorite(value, index))
        row.add_controller(drop)
        return row

    def _update_heads(self) -> None:
        """Headings over the folder's lists when two groups need telling
        apart, or when the favorites above would otherwise seem to run on
        into them (D81). Only a heading under another list keeps a gap."""
        groups = [lb.get_visible() for lb in self.lists]
        named = all(groups) or (self._favorites_shown() and any(groups))
        for i, head in enumerate(self.list_heads):
            head.set_visible(named and groups[i])
            head.set_margin_top(SECTION_GAP if i and groups[0] else 0)

    def _favorite_clicked(self, fav) -> None:
        if not fav.present:
            self.toast(_("“{name}” is not on this computer").format(name=paths.name(fav.path)))
            return
        # The terminal panel follows the folder on screen, so its shell (or
        # Open Terminal, D66) comes up with it.
        self.navigate(fav.path)

    def toggle_favorite(self, path: str) -> None:
        try:
            self.ws.set_favorite(path, not self.ws.is_favorite(path))
        except OpError as exc:
            self.show_error(exc)
            return
        self._favorites_changed()

    def move_favorite(self, path: str, index: int) -> bool:
        self.ws.move_favorite(path, index)
        # Later, not inside the drop handler: refilling removes the chip the
        # drop target belongs to.
        GLib.idle_add(self._favorites_changed)
        return True

    def _favorites_changed(self) -> bool:
        self.refresh()          # the section, the rows' stars and menus, the address star
        return GLib.SOURCE_REMOVE

    def _update_overview(self) -> None:
        ov = self._overview
        shown = ov is not None and ov.total > 0
        self.overview_btn.set_visible(shown)
        self.overview_title.set_visible(not shown)
        if not shown:
            self.overview_pop.popdown()
            return
        icon, style, tip = labels.overview_mark(ov)
        self.overview_mark.set_from_icon_name(icon)
        self.overview_mark.set_css_classes(style)
        self.overview_mark.set_tooltip_text(tip)
        box = self.overview_badges
        while (child := box.get_first_child()) is not None:
            box.remove(child)
        for kind, text, _tip in labels.overview_badges(ov):
            box.append(Gtk.Label(label=text, css_classes=["caption", "signal", kind]))
        if self.overview_pop.get_visible():
            self._fill_overview()

    def _overview_row(self, path, badges):
        parent, _sep, name = path.rpartition("/")
        title = Gtk.Box(spacing=4)
        if parent:
            title.append(Gtk.Label(label=parent + " /", css_classes=["dim-label", "caption"],
                                   ellipsize=Pango.EllipsizeMode.START, max_width_chars=22))
        title.append(Gtk.Label(label=name, xalign=0, css_classes=["heading"],
                               ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=30))
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, spacing=5)
        content.append(title)
        pills = Adw.WrapBox(child_spacing=4, line_spacing=4, wrap_policy=Adw.WrapPolicy.NATURAL)
        for kind, text, tip in badges:
            pills.append(Gtk.Label(label=text, css_classes=["caption", "signal", kind],
                                   tooltip_text=tip or None))
        content.append(pills)
        row = Gtk.Box(spacing=10)
        problem = any(kind == "problem" for kind, _, _ in badges)
        icon = "dialog-warning-symbolic" if problem else labels.REPO_ICON
        style = "problem" if problem else labels.repo_mark(True, self.statuses[path])[0]
        row.append(Gtk.Image(icon_name=icon, css_classes=["repo-mark", style], pixel_size=18))
        row.append(content)
        row.append(Gtk.Image(icon_name="go-next-symbolic", css_classes=["dim-label"], pixel_size=12))
        btn = Gtk.Button(child=row, css_classes=["flat", "overview-repo"], action_name="win.go",
                         action_target=GLib.Variant.new_string(path),
                         tooltip_text=_("Open this repo") + "\n" + path)
        btn.connect("clicked", lambda *_a: self.overview_pop.popdown())
        return btn

    def _fill_overview(self) -> None:
        box, ov = self.overview_box, self._overview
        while (child := box.get_first_child()) is not None:
            box.remove(child)
        if ov is None:
            return
        # Text lines start where the buttons' labels do (their padding).
        inset = 8
        box.append(Gtk.Label(label=labels.overview_heading(ov), xalign=0, wrap=True,
                             css_classes=["heading"], margin_start=inset, margin_top=4))
        box.append(Gtk.Label(label=labels.checked_text(self.ws.state.last_check), xalign=0,
                             css_classes=["caption", "dim-label"], margin_start=inset))
        if not ov.in_sync:
            rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            for path, badges in labels.overview_rows(ov, self.statuses):
                rows.append(self._overview_row(path, badges))
            box.append(Gtk.ScrolledWindow(child=rows, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                          propagate_natural_height=True, max_content_height=300,
                                          margin_top=4))
        # One plain list, no title and no lines (maintainer, D92): the check
        # first, then Sync Now's modes, each behind its icon. Flat, like the
        # folder bar's Sync Now list.
        choices = [("win.check", labels.CHECK_ICON, _("Check Remotes"), None)]
        choices += [(f"win.{mode.value}-all", labels.mode_icon(mode), labels.mode_name(mode),
                     labels.mode_help(mode)) for mode in labels.MODES]
        for i, (action, icon, name, tip) in enumerate(choices):
            line = Gtk.Box(spacing=10)
            line.append(Gtk.Image(icon_name=icon))
            line.append(Gtk.Label(label=name, xalign=0))
            btn = Gtk.Button(child=line, action_name=action, tooltip_text=tip,
                             css_classes=["flat"], margin_top=0 if i else 6)
            btn.connect("clicked", lambda *_a: self.overview_pop.popdown())
            box.append(btn)

    # ---- actions -------------------------------------------------------

    def _actions(self, app: Adw.Application) -> None:
        with_path = {"get": self.on_get, "free": self.on_free, "publish": self.on_publish,
                     "level": self.on_level,
                     "rename": self.on_rename, "remove": self.on_remove, "open": self.on_open,
                     "go": self.navigate, "favorite": self.toggle_favorite}
        # Sync Now in each mode: on a row (win.<mode>), the folder on screen
        # (win.<mode>-here) and every downloaded repo (win.<mode>-all, D65).
        for mode in labels.MODES:
            with_path[mode.value] = lambda p, m=mode: self.on_sync(p, m)
        for name, fn in with_path.items():
            a = Gio.SimpleAction.new(name, GLib.VariantType.new("s"))
            a.connect("activate", lambda _a, v, fn=fn: fn(v.get_string()))
            self.add_action(a)
        plain = {"go-up": self.go_up, "new-folder": self.on_new_folder,
                 "get-here": lambda: self.on_get(self.cwd),
                 "get-folder": lambda: self.on_get(self.cwd),
                 "overview": lambda: self.overview_btn.get_visible() and self.overview_btn.popup(),
                 "level-here": lambda: self.on_level(self.cwd),
                 "open-here": lambda: self.on_open(self.cwd), "refresh": self.on_refresh,
                 "check": self.on_check,
                 "schedule": self.on_schedule,
                 "import": self.on_import, "export": self.on_export, "login": self.on_login,
                 "change-root": self.on_change_root,
                 "favorite-here": lambda: self.cwd and self.toggle_favorite(self.cwd),
                 "favorites": lambda: self.favorites_btn.set_active(
                     not self.favorites_btn.get_active()),
                 "rename-selected": lambda: self._on_selected(self.on_rename)}
        for mode in labels.MODES:
            plain[f"{mode.value}-here"] = lambda m=mode: self.on_sync(self.cwd, m)
            plain[f"{mode.value}-all"] = lambda m=mode: self.on_sync("", m)
        for name, fn in plain.items():
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda _a, _v, fn=fn: fn())
            self.add_action(a)
        start = Gio.SimpleAction.new_stateful("autostart", None,
                                              GLib.Variant.new_boolean(autostart.enabled()))
        start.connect("change-state", self._autostart_changed)
        self.add_action(start)
        for name in ("show-forks", "show-archived"):
            a = Gio.SimpleAction.new_stateful(name, None, GLib.Variant.new_boolean(False))
            a.connect("change-state", self._flag_changed)
            self.add_action(a)
        for action, accels in (("win.go-up", ["<alt>Up", "<alt>Left"]), ("win.refresh", ["F5"]),
                               ("win.new-folder", ["<primary><shift>n"]),
                               ("win.rename-selected", ["F2"])):
            app.set_accels_for_action(action, accels)

    def _autostart_changed(self, action, value) -> None:
        try:
            autostart.set_enabled(value.get_boolean())
        except OSError as exc:
            self.show_error(exc)
            return
        action.set_state(GLib.Variant.new_boolean(autostart.enabled()))
        self.toast(_("Arboretum starts in the background when you log in") if autostart.enabled()
                   else _("Arboretum no longer starts when you log in"))

    def _on_close(self, *_a) -> bool:
        """Closing hides the window and the app keeps syncing in the background
        (D50); Quit in the menus ends it. Before a projects folder exists
        there is nothing to do in the background, so the app ends."""
        if not self.ws.cfg.root or self.get_application().tray is None:
            return self.term is not None and self.term.confirm_quit(self.get_application().quit)
        self.set_visible(False)
        if not self._told_background:
            self._told_background = True
            note = Gio.Notification.new(_("Arboretum is still running"))
            note.set_body(_("It keeps your repos in sync in the background. Open it again from "
                            "its icon in the top bar or from the app list; Quit in the icon's "
                            "menu ends it."))
            self.get_application().send_notification("background", note)
        return True

    def flag(self, name: str) -> bool:
        return self.lookup_action(name).get_state().get_boolean()

    def _flag_changed(self, action, value) -> None:
        action.set_state(value)
        self.repos.load()

    def _enable(self, name: str, on: bool) -> None:
        self.lookup_action(name).set_enabled(on)

    # ---- helpers -------------------------------------------------------

    def toast(self, text: str) -> None:
        self.toasts.add_toast(Adw.Toast(title=text, timeout=4))

    def alert(self, heading: str, body: str) -> None:
        dialogs.message(self, heading, body)

    def show_error(self, exc: BaseException) -> None:
        if not isinstance(exc, (OpError, TrashError, OSError)):
            traceback.print_exception(exc, file=sys.stderr)
        self.alert(_("That did not work"), str(exc))

    def run_task(self, fn, done=None, fail=None, quiet: bool = False, label: str | None = None,
                 cancel: progress.Cancel | None = None, silent: bool = False) -> None:
        """Run workspace work off the UI thread, one task at a time. *fn* may
        pass self.report to the workspace to fill the bottom bar. With
        *cancel* (the token *fn* hands to the workspace) the bar offers Stop.
        A *silent* task (the scheduled background work) keeps the bar hidden
        unless the user asks for something while it runs (maintainer, D72)."""
        if self.busy:
            if not quiet:
                # The user waits on hidden work: let them see what and stop it.
                self._show_status()
                self.toast(_("Wait until the current task is finished"))
            return
        self.busy = True
        self._cancel = cancel
        self.stop_btn.set_visible(cancel is not None)
        self.stop_btn.set_sensitive(True)
        self.stop_btn.set_label(_("Stop"))
        self.status_title.set_text(label or _("Working…"))
        self.status_detail.set_text("")
        self._set_fraction(None)
        # Quick tasks finish before the bar shows, so it does not flicker.
        if not silent:
            self._status_timer = GLib.timeout_add(400, self._show_status)

        def work():
            try:
                res, exc = fn(), None
            except Exception as e:      # reported in the UI thread
                res, exc = None, e
            GLib.idle_add(self._task_done, res, exc, done, fail)
        threading.Thread(target=work, daemon=True).start()

    def stop_task(self) -> None:
        """Ask the running task to stop; it ends at its next safe point."""
        if self._cancel is None or self._cancel.cancelled:
            return
        self._cancel.cancel()
        self.stop_btn.set_sensitive(False)
        self.stop_btn.set_label(_("Stopping…"))

    def _task_done(self, res, exc, done, fail) -> bool:
        self.busy = False
        self._cancel = None
        self.stop_btn.set_visible(False)
        self._hide_status()
        if exc is None:
            if done:
                done(res)
        elif not (fail and fail(exc)):
            self.show_error(exc)
        if self.ws.cfg.root:
            self.refresh()
            self.repos.remark()
        return GLib.SOURCE_REMOVE

    def report_results(self, results: list[engine.Result], kind: str) -> None:
        good = [r for r in results if r.outcome == engine.OK]
        bad = [r for r in results if r.outcome in (engine.ATTENTION, engine.ERROR)]
        stopped = [r for r in results if r.message == engine.STOPPED]
        if stopped:
            self.toast(ngettext("Stopped: {done} finished, {left} repo left as it was",
                                "Stopped: {done} finished, {left} repos left as they were",
                                len(stopped)).format(done=len(good), left=len(stopped)))
        if bad:
            body = "\n".join(f"{r.path}: {labels.result_text(r.message)}" for r in bad)
            heading = ngettext("{n} repo needs attention", "{n} repos need attention",
                               len(bad)).format(n=len(bad))
            if any(r.message.endswith("login to the remote failed") for r in bad):
                dialogs.confirm(self, heading, body, [("login", _("Log In…"), "suggested")],
                                lambda _r: self.on_login())
            else:
                self.alert(heading, body)
        elif good and kind == "check":
            self.toast(_("Remotes checked"))
        elif good:
            text = (ngettext("{n} repo downloaded", "{n} repos downloaded", len(good)) if kind == "get"
                    else ngettext("{n} repo synced", "{n} repos synced", len(good)))
            self.toast(text.format(n=len(good)))
        else:
            self.toast(_("Nothing to do"))

    # ---- browsing ------------------------------------------------------

    def show_browser(self) -> None:
        self.stack.set_visible_child_name("main")
        self.cwd = ""
        self.refresh()
        # Left to GTK, the first focus lands on the first row and selects it,
        # which also moves the terminal there; nothing is selected at start.
        self.set_focus(self.menu_btn)
        if not self._timer and not os.environ.get("ARBORETUM_SNAPSHOT"):
            # One tick a minute; each schedule decides for itself (D63).
            self._tick()
            self._timer = GLib.timeout_add_seconds(60, self._tick)

    def navigate(self, rel: str) -> None:
        self.cwd = rel
        self.refresh()

    def go_up(self) -> None:
        if self.cwd:
            self.navigate(paths.parent(self.cwd))

    def refresh(self) -> None:
        try:
            items = browse.list_folder(self.ws, self.cwd)
        except (OpError, disk.UnsafePath, OSError) as exc:
            if self.cwd:
                self.cwd = paths.parent(self.cwd)
                self.refresh()
            else:
                self.show_error(exc)
            return
        self.items = {i.path: i for i in items}
        # Keep the selection across a refresh: it is the repos panel's target.
        sel = self.selected_row()
        keep = sel.item.path if sel is not None else None
        self._unselecting = True
        for lb in self.lists:
            lb.remove_all()
        self._unselecting = False
        self.rows = {}
        groups = ([i for i in items if browse.downloaded(i)],
                  [i for i in items if not browse.downloaded(i)])
        for lb, group in zip(self.lists, groups, strict=True):
            for item in group:
                row = self._row(item)
                self.rows[item.path] = row
                lb.append(row)
            lb.set_visible(bool(group))
        if keep in self.rows:
            self.select_item(keep)
        self._update_pathbar()
        self._fill_favorites()
        self._update_heads()
        self._update_bar(bool(items))
        self._selection_changed()
        if self.term is not None:
            self.term.prune()
        self._token += 1
        self._load_details(self._token, items)

    def _on_active(self, *_a) -> None:
        """Back from another window, where a repo may have changed: read git
        status again, so no badge or warning is about the past (D95). The
        rows stay; a running task refreshes by itself when it ends."""
        if self.is_active():
            self.quota.refresh(FRESH_SECONDS)
        if self.is_active() and self.ws.cfg.root and not self.busy:
            self._token += 1
            self._load_details(self._token, list(self.items.values()))

    def on_refresh(self) -> None:
        self.run_task(self.ws.scan, lambda res: res[0].added and self.toast(
            ngettext("{n} new repo found", "{n} new repos found", len(res[0].added))
            .format(n=len(res[0].added))), label=_("Scanning the projects folder"))

    def _update_pathbar(self) -> None:
        while (child := self.address.get_first_child()) is not None:
            self.address.remove(child)
        parts = self.cwd.split("/") if self.cwd else []
        crumbs = [("", Path(self.ws.root).name)] + [("/".join(parts[:i + 1]), p) for i, p in enumerate(parts)]
        self._crumb_repo = None
        for i, (rel, name) in enumerate(crumbs):
            if i:
                self.address.append(Gtk.Image(icon_name="go-next-symbolic", css_classes=["crumb-sep"]))
            image = None
            if i == 0:
                image = Gtk.Image(icon_name="user-home-symbolic")
            elif rel in self.ws.tree.entries:
                item = self.items_for(rel)
                image = Gtk.Image(icon_name=labels.icon(item), css_classes=labels.icon_style(item))
                self._crumb_repo = (rel, image)     # recoloured once git status is in
            # Not Adw.ButtonContent: outside a button it trips a GTK critical.
            content = Gtk.Box(spacing=6)
            if image is not None:
                content.append(image)
            content.append(Gtk.Label(label=name))
            if i == len(crumbs) - 1:
                # Where we are: plain text, not a button, so it reads as "here".
                content.add_css_class("crumb-here")
                self.address.append(content)
            else:
                self.address.append(Gtk.Button(child=content, css_classes=["flat"], action_name="win.go",
                                               action_target=GLib.Variant.new_string(rel),
                                               tooltip_text=rel or str(self.ws.root)))
        self._enable("go-up", bool(self.cwd))
        starred = self.ws.is_favorite(self.cwd)
        self.fav_here_btn.set_visible(bool(self.cwd))     # the root cannot be one
        self.fav_here_btn.set_icon_name("starred-symbolic" if starred else "non-starred-symbolic")
        self.fav_here_btn.set_tooltip_text(_("Remove From Favorites") if starred
                                           else _("Add to Favorites"))
        if starred:
            self.fav_here_btn.add_css_class("fav-star")
        else:
            self.fav_here_btn.remove_css_class("fav-star")
        # A deep path scrolls; keep the end, where we are, in view.
        GLib.idle_add(self._address_to_end)

    def _address_to_end(self) -> bool:
        adj = self.address_scroll.get_hadjustment()
        adj.set_value(adj.get_upper() - adj.get_page_size())
        return False

    def _update_bar(self, has_items: bool) -> None:
        ws, cwd = self.ws, self.cwd
        entry = ws.tree.entries.get(cwd)
        holder = ws.tree.entry_containing(cwd) if cwd else None
        state = disk.probe(ws.root, entry) if entry else None
        in_tree = cwd == "" or cwd in ws.tree.all_folders() or entry is not None
        # The sync controls only where the tree reaches; with nothing in it
        # the bar goes (New Folder lives in the address row, D76).
        self.sync_settings.set_visible(in_tree)
        self._enable("get-folder", entry is None and in_tree)
        if in_tree:
            self._fill_levels()
        placeholder = state in (DiskState.PLACEHOLDER, DiskState.MISSING)
        inside_unfetched = holder is not None and disk.probe(ws.root, holder) != DiskState.FETCHED
        self._enable("new-folder", not inside_unfetched)
        self.lists_box.set_visible(has_items)
        self.empty.set_visible(not has_items)
        self.empty_get.set_visible(placeholder)
        if placeholder:
            self.empty.set_icon_name(labels.REPO_ICON)
            self.empty.set_title(_("Not downloaded yet"))
            self.empty.set_description(_("This repo has a place in the tree. Get downloads it now."))
        else:
            self.empty.set_icon_name("folder-symbolic")
            self.empty.set_title(_("Empty folder"))
            self.empty.set_description(
                _("Create folders, or open Repos and place your GitHub repos here.")
                if holder is None else "")

    def _dropdown(self) -> Gtk.DropDown:
        """The automatic sync setting: the sync icon and always "Auto Sync",
        green while it is on here (maintainer, D75); the open list shows
        Default / Off / On / On (commit) (D58), what Default means here, and a
        check beside the one chosen."""
        def button_setup(_f, li):
            box = Gtk.Box(spacing=6)
            box.append(Gtk.Image(icon_name=labels.SYNC_ICON))
            box.append(Gtk.Label(label=_("Auto Sync"), xalign=0))
            li.set_child(box)

        def list_setup(_f, li):
            box = Gtk.Box(spacing=8, css_classes=["setting-item"])
            box.append(Gtk.Label(xalign=0))
            box.append(Gtk.Label(xalign=0, css_classes=["dim-label"], hexpand=True))
            box.append(Gtk.Image(icon_name="object-select-symbolic"))
            li.set_child(box)

        # The list's own selection follows the pointer while the popup is
        # open, so the check is drawn from the drop-down's chosen item.
        bound = set()

        def mark(li):
            # Chosen: green check and bold name, so it never looks like the
            # grey row under the pointer.
            box, chosen = li.get_child(), li.get_position() == dd.get_selected()
            box.get_last_child().set_opacity(1 if chosen else 0)
            if chosen:
                box.add_css_class("chosen")
            else:
                box.remove_css_class("chosen")

        def list_bind(_f, li):
            name = li.get_child().get_first_child()
            hint = name.get_next_sibling()
            name.set_label(li.get_item().get_string())
            ch = self._bar_choices
            default = ch is not None and ch.inherit and li.get_position() == 0
            hint.set_label(ch.hint if default else "")
            bound.add(li)
            mark(li)

        factories = []
        for setup, bind in ((button_setup, None), (list_setup, list_bind)):
            f = Gtk.SignalListItemFactory()
            f.connect("setup", setup)
            if bind is not None:
                f.connect("bind", bind)
            factories.append(f)
        factories[1].connect("unbind", lambda _f, li: bound.discard(li))
        dd = Gtk.DropDown(valign=Gtk.Align.CENTER, factory=factories[0], list_factory=factories[1])
        dd.connect("notify::selected", lambda *_a: [mark(li) for li in bound])
        dd.connect("notify::selected", self._on_bar_setting)
        return dd

    def _fill_levels(self) -> None:
        ch = self._bar_choices = dialogs.level_choices(self.ws, self.cwd)
        eff = self.ws.effective(self.cwd)
        self._filling_bar = True
        try:
            self.level_dd.set_model(Gtk.StringList.new(ch.levels))
            self.level_dd.set_selected(ch.level)
        finally:
            self._filling_bar = False
        tip = labels.level_help(eff.level)
        if eff.level > Level.FREE:
            tip += "\n\n" + dialogs.when_help(self.ws)
        self.level_dd.set_tooltip_text(_("Automatic sync") + ": " + tip)
        if eff.level > Level.FREE:
            self.level_dd.add_css_class("auto-on")
        else:
            self.level_dd.remove_css_class("auto-on")

    def _on_bar_setting(self, *_a) -> None:
        if self._filling_bar or self._bar_choices is None:
            return
        path, ch = self.cwd, self._bar_choices
        lv = dialogs.chosen_setting(ch, self.level_dd.get_selected())
        new = Level.parse(lv) if lv else ch.base_level
        if new >= Level.SYNC and new > self.ws.effective(path).level:
            # Pushing (and auto commit) should not start from a slip of the mouse.
            dialogs.confirm(
                self, _("Turn on automatic sync with commits?") if new == Level.AUTOCOMMIT
                else _("Turn on automatic sync?"),
                labels.level_help(new) + "\n\n" + dialogs.when_help(self.ws) + "\n\n"
                + _("Applies to this item and to everything inside it that has no setting of its "
                    "own. Only this computer is affected."),
                [("on", _("Turn On"), "suggested")],
                lambda _r: self._save_level(path, lv), on_cancel=self._fill_levels)
        else:
            self._save_level(path, lv)

    def _save_level(self, path: str, level: str | None) -> None:
        if self.busy:
            self.toast(_("Wait until the current task is finished"))
            self._fill_levels()
            return

        def work():
            self.ws.set_level(path, clear=True)
            if level:
                self.ws.set_level(path, level)
        self.run_task(work, lambda _r: self.toast(_("Automatic sync saved")),
                      label=_("Saving the automatic sync setting"))

    def items_for(self, rel: str) -> Item:
        e = self.ws.tree.entries[rel]
        return Item(paths.name(rel), rel, Kind.REPO, state=disk.probe(self.ws.root, e))

    def _row(self, item: Item, in_favorites: bool = False) -> Adw.ActionRow:
        # The name with its badges right beside it (maintainer, D61), built
        # here because an action row's title takes no widgets. Repos, loose
        # repos and project folders say what they are in badges; a folder
        # keeps "N repos" as a line under its name.
        badged = item.kind in (Kind.REPO, Kind.LOOSE_REPO, Kind.PROJECT)
        row = Adw.ActionRow(activatable=True, use_markup=False)
        row.mark = Gtk.Image(icon_name=labels.icon(item), css_classes=labels.icon_style(item))
        # width_chars keeps a squeezed name readable (it once read "l-i-b");
        # no more than the name's length, so a short name leaves no gap
        # before its badges.
        name = Gtk.Label(label=item.name, xalign=0, ellipsize=Pango.EllipsizeMode.END,
                         css_classes=["row-name"], width_chars=min(6, len(item.name)), max_width_chars=60)
        # Wraps onto more lines rather than squeezing the name: with the
        # terminal open a row is narrow and once read "l-i-b".
        row.signals = Adw.WrapBox(child_spacing=4, line_spacing=4, valign=Gtk.Align.CENTER,
                                  halign=Gtk.Align.START, hexpand=True)
        line = Gtk.Box(spacing=10)
        line.append(name)
        if self.ws.is_favorite(item.path) and not in_favorites:
            line.append(Gtk.Image(icon_name="starred-symbolic", pixel_size=12,
                                  css_classes=["fav-star"], tooltip_text=_("Favorite")))
        line.append(row.signals)
        # margin_start: the gap a row's own title keeps from its icon.
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True,
                       margin_top=8, margin_bottom=8, margin_start=6)
        text.append(line)
        sub = "" if badged else labels.subtitle(item)
        if sub:
            text.append(Gtk.Label(label=sub, xalign=0, css_classes=["caption", "dim-label"]))
        # Prefixes stack leftwards: the text first, so the mark ends up before it.
        row.add_prefix(text)
        row.add_prefix(row.mark)
        self._fill_signals(row, labels.info_badges(item))
        eff = item.level
        if eff and (item.explicit or eff.level > Level.FREE):
            badge = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER, css_classes=["caption", "signal", "neutral"],
                            tooltip_text=_("Automatic sync") + ": " + labels.level_help(eff.level))
            badge.append(Gtk.Image(icon_name=labels.SYNC_ICON, pixel_size=12))
            badge.append(Gtk.Label(label=labels.level_name(eff.level)))
            row.add_suffix(badge)
        last = item.last
        row.warning = None
        if last and engine.needs_look(last.get("outcome"), last.get("message")):
            # A downloaded repo's waits for its git status, which tells
            # whether the trouble is still there (D95).
            row.warning = Gtk.Image(icon_name="dialog-warning-symbolic", tooltip_text=last.get("message"),
                                    visible=item.state != DiskState.FETCHED)
            row.add_suffix(row.warning)
        menu = self._menu(item)
        row.add_suffix(Gtk.MenuButton(icon_name="view-more-symbolic", menu_model=menu,
                                      valign=Gtk.Align.CENTER, css_classes=["flat"],
                                      tooltip_text=_("More")))
        click = Gtk.GestureClick(button=3)
        click.connect("pressed", self._context_menu, row, menu)
        row.add_controller(click)
        row.item = item
        return row

    def _context_menu(self, gesture, n, x, y, row, menu) -> None:
        pop = Gtk.PopoverMenu.new_from_model(menu)
        pop.set_parent(row)
        pop.set_has_arrow(False)
        rect = Gdk_rect(x, y)
        pop.set_pointing_to(rect)
        pop.connect("closed", lambda p: GLib.idle_add(p.unparent))
        pop.popup()

    def _menu(self, item: Item) -> Gio.Menu:
        def add(section, label, action):
            section.append(label, Gio.Action.print_detailed_name(action, GLib.Variant.new_string(item.path)))

        def add_syncs(section):
            sub = Gio.Menu()
            for mode in labels.MODES:
                add(sub, labels.mode_name(mode), f"win.{mode.value}")
            section.append_submenu(_("Sync Now"), sub)
        first, second = Gio.Menu(), Gio.Menu()
        if item.kind == Kind.REPO:
            if item.state in (DiskState.PLACEHOLDER, DiskState.MISSING):
                # Only in the menu (maintainer, D62), like Remove From Computer.
                add(first, _("Get"), "win.get")
            if item.state == DiskState.FETCHED:
                add_syncs(first)
                add(first, _("Open in Files"), "win.open")
            add(first, _("Automatic Sync…"), "win.level")
        elif item.kind == Kind.FOLDER:
            add(first, _("Get All"), "win.get")
            add_syncs(first)
            add(first, _("Automatic Sync…"), "win.level")
            add(first, _("Open in Files"), "win.open")
        elif item.kind in (Kind.FILE, Kind.LINK):
            add(first, _("Open"), "win.open")
        else:
            add(first, _("Open in Files"), "win.open")
        if (item.kind in (Kind.FOLDER, Kind.PROJECT, Kind.LOOSE_REPO, Kind.DIR) and not item.repos
                and self.ws.tree.entry_containing(item.path) is None):
            add(first, _("Publish to GitHub…"), "win.publish")
        if item.kind not in (Kind.FILE, Kind.LINK):
            add(first, _("Remove From Favorites") if self.ws.is_favorite(item.path)
                else _("Add to Favorites"), "win.favorite")
        if item.kind == Kind.REPO and item.state == DiskState.FETCHED:
            # Only in the menu (maintainer, D62): not worth a button on every row.
            add(second, _("Remove From Computer…"), "win.free")
        if item.state != DiskState.MISSING:
            add(second, _("Rename…"), "win.rename")
        add(second, _("Remove…") if item.in_tree else _("Move to Trash…"), "win.remove")
        menu = Gio.Menu()
        menu.append_section(None, first)
        menu.append_section(None, second)
        return menu

    def _load_details(self, token: int, items: list[Item]) -> None:
        """git status of the downloaded repos on screen and below it, read off
        the UI thread: repo rows get their detail and what they have waiting,
        folder rows how many repos below have something waiting, and inside
        a repo the banner says it (D60). Every downloaded repo is read, not
        only those below: the header sums them all up in any folder (D65).
        Local only; the remotes are looked at by on_check and the timer."""
        last = {p: r for p, r in self.ws.state.last_sync.items() if isinstance(r, dict)}

        def work():
            try:
                statuses = self.ws.repo_statuses("")
            except Exception:       # a vanished root: nothing to show
                statuses = {}
            GLib.idle_add(apply, statuses)

        def apply(statuses):
            if token != self._token:
                return GLib.SOURCE_REMOVE
            self.statuses = statuses
            failed = {p for p, st in statuses.items() if p in last
                      and engine.still_failed(last[p].get("outcome"), last[p].get("message"), st)}
            for row in (*self.rows.values(), *self.fav_rows.values()):
                if getattr(row, "warning", None) is not None and row.item.state == DiskState.FETCHED:
                    row.warning.set_visible(row.item.path in failed or row.item.path not in statuses)
            self._overview = overview(statuses, failed)
            self._update_overview()
            for item in items:
                row = self.rows.get(item.path)
                if row is None:
                    continue
                if item.kind == Kind.REPO and item.path in statuses:
                    st = statuses[item.path]
                    self._color_mark(row.mark, statuses, item.path)
                    self._fill_signals(row, labels.status_badges(st))
                elif item.kind == Kind.FOLDER:
                    self._fill_signals(row, labels.folder_signal_texts(tally(statuses, item.path)))
            # Only a repo git status was read for, as for the rows: a repo
            # not downloaded has none and keeps its red (it turned green).
            for path, row in self.fav_rows.items():
                if path in statuses and getattr(row, "mark", None) is not None:
                    self._color_mark(row.mark, statuses, path)
                    self._fill_signals(row, labels.status_badges(statuses[path]))
            if self._crumb_repo is not None and self._crumb_repo[0] in statuses:
                self._color_mark(self._crumb_repo[1], statuses, self._crumb_repo[0])
            self._refresh_banner()
            if self.term is not None:
                self.term.refresh_mark()
            return GLib.SOURCE_REMOVE
        threading.Thread(target=work, daemon=True).start()

    def badges_for(self, path: str) -> list[tuple[str, str, str]]:
        """The badges *path*'s row shows (or would show) in the list, for the
        terminal header (maintainer, D67): a repo's, also for a folder inside
        it; a folder's counts of what waits below it."""
        entry = self.ws.tree.entry_containing(path) if path else None
        if entry is not None:
            st = self.statuses.get(entry.path)
            if st is not None:
                return labels.status_badges(st)
            return labels.info_badges(self.items.get(entry.path) or self.items_for(entry.path))
        item = self.items.get(path) or self._item_at(path)
        out = labels.info_badges(item) if item is not None else []
        if item is None or item.kind == Kind.FOLDER:
            out += labels.folder_signal_texts(tally(self.statuses, path))
        return out

    def _item_at(self, path: str) -> Item | None:
        """*path* as its parent's listing has it; None for the root or when
        it cannot be listed."""
        if not path:
            return None
        try:
            items = browse.list_folder(self.ws, paths.parent(path))
        except (OpError, disk.UnsafePath, OSError):
            return None
        return next((i for i in items if i.path == path), None)

    @staticmethod
    def _color_mark(image: Gtk.Image, statuses: dict, path: str) -> None:
        style, tip = labels.repo_mark(True, statuses.get(path))
        image.set_css_classes(["repo-mark", style])
        image.set_tooltip_text(tip)

    @staticmethod
    def _fill_signals(row, pills: list[tuple[str, str, str]]) -> None:
        box = row.signals
        while (child := box.get_first_child()) is not None:
            box.remove(child)
        for kind, text, tip in pills:
            box.append(Gtk.Label(label=text, css_classes=["caption", "signal", kind],
                                 tooltip_text=tip or None))

    def _refresh_banner(self) -> None:
        # Selection can change while the background git status read is running.
        row = self.selected_row()
        if row is not None and row.item.kind == Kind.REPO:
            self._update_banner(row.item.path if row.item.state == DiskState.FETCHED else None)
            return
        holder = self.ws.tree.entry_containing(self.cwd) if self.cwd else None
        self._update_banner(holder.path if holder is not None else None)

    def _update_banner(self, repo: str | None) -> None:
        st = self.statuses.get(repo) if repo is not None else None
        sig = signals(st) if st is not None else None
        if sig is None or not sig.any:
            self.banner.set_visible(False)
            self.bar.set_visible(self.sync_settings.get_visible())
            self._banner_action = None
            return
        if sig.changed and sig.incoming and sig.outgoing:
            # Diverged with edits: a sync can only replay commits on a clean tree.
            mode = Mode.COMMIT
        elif sig.outgoing and sig.incoming:
            mode = Mode.SYNC
        elif sig.outgoing:
            mode = Mode.PUSH        # nothing to pull: Push says it (D71)
        elif sig.incoming:
            mode = Mode.PULL
        else:
            mode = Mode.COMMIT
        label = labels.mode_name(mode)
        self._banner_action = (repo, mode)
        # The colour of the row's badge for what matters most, as the mark
        # picks it (D61): changes first (maintainer, D69).
        kind = "changed" if sig.changed else "outgoing" if sig.outgoing else "incoming"
        self.banner.set_css_classes(["repo-action", kind])
        self.banner_text.set_label(labels.action_summary(sig))
        self.banner.set_tooltip_text(f"{repo}\n{labels.banner_text(sig)}")
        self.banner_btn.set_label(label)
        self.banner.set_visible(True)
        self.bar.set_visible(True)

    def _banner_clicked(self) -> None:
        if self._banner_action is not None:
            self.on_sync(*self._banner_action)

    def on_schedule(self) -> None:
        def save(check: int, sync: int) -> None:
            try:
                self.ws.set_intervals(check=check, sync=sync)
            except (OpError, OSError) as exc:
                self.show_error(exc)
                return
            self.toast(_("Schedule saved"))
        dialogs.schedule_dialog(self, self.ws, save)

    def on_check(self) -> None:
        """Main menu: look at every remote now (D60)."""
        if not any(self.ws.downloaded(e) for e in self.ws.entries("")):
            self.toast(_("No downloaded repos to check"))
            return
        c = progress.Cancel()
        self._last_check = time.monotonic()
        self.run_task(lambda: self.ws.check(report=self.report, cancel=c),
                      lambda res: self.report_results(res, "check"), label=_("Checking remotes"), cancel=c)

    def on_row_activated(self, _list, row) -> None:
        item = row.item
        if item.enterable:
            self.navigate(item.path)
        elif item.kind in (Kind.FILE, Kind.LINK):
            if item.kind == Kind.FILE and self.term is not None:
                try:
                    if self.term.open_file(item.path):
                        self.term_btn.set_active(True)
                        return
                except (OpError, OSError, GLib.Error) as exc:
                    self.show_error(exc)
                    return
            self.on_open(item.path)

    def place_target(self) -> str:
        # The repos panel asks before the list exists.
        row = self.selected_row()
        return browse.place_target(self.cwd, row.item if row is not None else None)

    def display_path(self, rel: str) -> str:
        # Built before the first-run dialog has picked a root, so no root is normal here.
        head = [Path(self.ws.cfg.root).name] if self.ws.cfg.root else []
        return " › ".join(head + (rel.split("/") if rel else []))

    def _on_selected(self, fn) -> None:
        row = self.selected_row()
        # Not on a row the agents view covers (D120).
        if row is not None and not self.agents_btn.get_active():
            fn(row.item.path)

    # Two lists, one selection: selecting in one clears the other.
    def selected_row(self):
        for lb in getattr(self, "lists", ()):
            if (row := lb.get_selected_row()) is not None:
                return row
        return None

    def select_item(self, path: str) -> None:
        row = self.rows[path]
        row.get_parent().select_row(row)

    def reveal(self, path: str) -> None:
        """Point the left side at *path*: open its parent folder and select
        its row, scrolled into view (a terminal tab, D86). Selecting moves
        the terminal there too, which is where it already is."""
        cwd, sel = browse.reveal_target(path)
        if cwd != self.cwd:
            self.navigate(cwd)
        if sel in self.rows:
            self.select_item(sel)
            GLib.idle_add(self._scroll_to_row, self.rows[sel])
        else:
            self.unselect_rows()

    def _scroll_to_row(self, row) -> bool:
        # After layout: a freshly filled list has no allocation yet.
        ok, bounds = row.compute_bounds(self.list_scroll.get_child())
        if ok:
            adj = self.list_scroll.get_vadjustment()
            top, bottom = bounds.get_y(), bounds.get_y() + bounds.get_height()
            if top < adj.get_value():
                adj.set_value(top)
            elif bottom > adj.get_value() + adj.get_page_size():
                adj.set_value(bottom - adj.get_page_size())
        return GLib.SOURCE_REMOVE

    def unselect_rows(self) -> None:
        for lb in self.lists:
            lb.unselect_all()

    def _row_selected(self, lb, row) -> None:
        if self._unselecting:
            return
        if row is not None:
            self._unselecting = True
            for other in self.lists:
                if other is not lb:
                    other.unselect_all()
            self._unselecting = False
        self._selection_changed()

    def _open_outside_terminal(self) -> None:
        row = self.selected_row()
        rel = browse.terminal_target(self.cwd, row.item if row is not None else None,
                                     self.ws.tree.entry_containing)
        try:
            folder = disk.safe_path(self.ws.root, rel) if rel is not None else None
        except disk.UnsafePath as exc:
            self.show_error(exc)
            return
        if folder is None or not folder.is_dir():
            self.toast(_("Select a folder that is on this computer"))
            return
        try:
            system.open_terminal(str(folder))
        except OSError as exc:
            self.show_error(exc)

    def _selection_changed(self) -> None:
        self._refresh_banner()
        self.repos.update_button()
        if self.term is not None:
            row = self.selected_row()
            self.term.follow(browse.terminal_target(
                self.cwd, row.item if row is not None else None, self.ws.tree.entry_containing))

    # One width for both panels, so switching between them does not move
    # the divider (maintainer, D52); after a drag it is kept in ui.json.
    _PANEL_WIDTH = 480
    _MIN_CONTENT = 360

    def _panel_toggled(self, btn, name: str) -> None:
        if self._switching_panel:
            return
        self._switching_panel = True
        try:
            if btn.get_active():
                for other, b in self._panel_btns.items():
                    if other != name:
                        b.set_active(False)
                self.side.set_visible_child_name(name)
                self.side.set_visible(True)
                self._place_divider()
            else:
                self.side.set_visible(False)
        finally:
            self._switching_panel = False
        self._sidebar_toggled()

    def _panel_width(self) -> int:
        width = self._ui.get("panel_width", self._PANEL_WIDTH)
        if isinstance(width, dict):     # first build kept one width per panel
            width = width.get("terminal") or max(width.values(), default=self._PANEL_WIDTH)
        return int(width)

    def _place_divider(self) -> None:
        width = self._panel_width()
        total = self.paned.get_width() or self.get_width() or self.get_default_size()[0]
        self._placing = True
        self.paned.set_position(max(self._MIN_CONTENT, total - int(width)))
        self._placing = False

    def _panel_dragged(self, *_a) -> None:
        total = self.paned.get_width()
        if self._placing or not self.side.get_visible() or total <= 0:
            return
        width = total - self.paned.get_position()
        if self._ui.get("panel_width") == width:
            return
        self._ui["panel_width"] = width
        if self._ui_timer:
            GLib.source_remove(self._ui_timer)
        self._ui_timer = GLib.timeout_add(600, self._save_ui)

    def _save_ui(self) -> bool:
        self._ui_timer = 0
        try:
            config.save_ui(self._ui)
        except OSError:
            pass        # a lost width is not worth an error dialog
        return GLib.SOURCE_REMOVE

    def _sidebar_toggled(self, *_a) -> None:
        shown = self.side.get_visible()
        page = self.side.get_visible_child_name()
        # One set of window buttons, at the right edge: the panel's header has them.
        self.main_header.set_show_end_title_buttons(not shown)
        if shown and page == "repos":
            self.repos.ensure_loaded()
        if self.term is not None:
            self.term.set_shown(shown and page == "terminal", focus=shown and page == "terminal")

    # ---- operations ----------------------------------------------------

    def _count(self, path: str) -> int:
        return len(self.ws.entries(path)) if path not in self.ws.tree.entries else 1

    def on_get(self, path: str) -> None:
        n = sum(1 for e in self.ws.entries(path)
                if disk.probe(self.ws.root, e) in (DiskState.PLACEHOLDER, DiskState.MISSING))
        def run(*_a) -> None:
            c = progress.Cancel()
            self.run_task(lambda: self.ws.get([path], report=self.report, cancel=c),
                          lambda res: self.report_results(res, "get"), label=_("Downloading"), cancel=c)
        if n > CONFIRM_GET_ABOVE:
            dialogs.confirm(self, ngettext("Download {n} repo?", "Download {n} repos?", n).format(n=n),
                            _("Every repo below this folder that is not downloaded yet is cloned now."),
                            [("go", _("Download"), "suggested")], run)
        elif n == 0:
            self.toast(_("Everything here is downloaded already"))
        else:
            run()

    def on_sync(self, path: str, mode: Mode = Mode.SYNC) -> None:
        """Sync Now in the mode the user picked; the folders' automatic
        settings play no part (D54). Downloaded repos only (D48)."""
        def run(message: str | None = None) -> None:
            c = progress.Cancel()
            self.run_task(lambda: self.ws.sync([path], mode=mode, message=message, report=self.report,
                                               cancel=c),
                          lambda res: self.report_results(res, "sync"), label=_("Syncing"), cancel=c)
        if self._count(path) == 0:
            self.toast(_("No repos here"))
            return
        n = sum(1 for e in self.ws.entries(path) if self.ws.downloaded(e))
        if n == 0:
            self.toast(_("No downloaded repos here; use Get All Here in the main menu"))
            return
        name = paths.name(path) if path else Path(self.ws.cfg.root).name
        if mode == Mode.COMMIT:
            heading = (_("Commit and sync “{name}”").format(name=name) if path in self.ws.tree.entries
                       else ngettext("Commit and sync {n} downloaded repo",
                                     "Commit and sync {n} downloaded repos", n).format(n=n))
            dialogs.commit_message(self, heading,
                                   _("Changes from {machine}").format(machine=self.ws.cfg.machine_name),
                                   run)
            return
        if path in self.ws.tree.entries:
            run()
            return
        heading = {
            Mode.PULL: ngettext("Pull {n} downloaded repo now?", "Pull {n} downloaded repos now?", n),
            Mode.PUSH: ngettext("Push {n} downloaded repo now?", "Push {n} downloaded repos now?", n),
        }.get(mode) or ngettext("Sync {n} downloaded repo now?", "Sync {n} downloaded repos now?", n)
        dialogs.confirm(self, heading.format(n=n), labels.mode_help(mode),
                        [("go", labels.mode_name(mode), "suggested")], lambda _r: run())

    def on_level(self, path: str) -> None:
        dialogs.level_dialog(self, self.ws, path, lambda lv: self._save_level(path, lv))

    def on_new_folder(self) -> None:
        dialogs.ask_name(self, _("New Folder"), "", _("Create"), lambda name: self.run_task(
            lambda: self.ws.mkdir(paths.join(self.cwd, name))))

    def on_rename(self, path: str) -> None:
        dialogs.ask_name(self, _("Rename"), paths.name(path), _("Rename"), lambda name: self.run_task(
            lambda: self.ws.move(path, paths.join(paths.parent(path), name))))

    def on_remove(self, path: str) -> None:
        item = self.items.get(path)
        name = paths.name(path)
        if item is None:
            return
        if item.kind == Kind.REPO and item.state == DiskState.FETCHED:
            dialogs.confirm(
                self, _("Remove “{name}”?").format(name=name),
                _("Remove From Computer moves the folder to the trash and leaves an empty folder; the "
                  "repo stays in the tree and Get downloads it again. Remove From Tree also takes it "
                  "out of the tree on every computer. The repository on GitHub is never touched."),
                [("local", _("Remove From Computer"), ""), ("tree", _("Remove From Tree"), "destructive")],
                lambda r: self._remove(path, r == "tree"))
        elif item.kind == Kind.REPO:
            dialogs.confirm(
                self, _("Remove “{name}” from the tree?").format(name=name),
                _("The empty folder goes away on every computer. The repository on GitHub is never "
                  "touched."), [("tree", _("Remove From Tree"), "destructive")],
                lambda _r: self._remove(path, True))
        elif item.kind == Kind.FOLDER:
            dialogs.confirm(
                self, _("Remove “{name}” from the tree?").format(name=name),
                _("The folder and every repo in it leave the tree on every computer. Downloaded repos "
                  "and other files in it go to the trash."),
                [("tree", _("Remove From Tree"), "destructive")], lambda _r: self._remove(path, True))
        else:
            dialogs.confirm(self, _("Move “{name}” to the trash?").format(name=name), "",
                            [("trash", _("Move to Trash"), "destructive")],
                            lambda _r: self._remove(path, False))

    def on_publish(self, path: str) -> None:
        self.run_task(lambda: self.ws.publish_plan(path, report=self.report), self._ask_publish,
                      label=_("Counting files"))

    def _ask_publish(self, plan) -> None:
        name = paths.name(plan.path)
        if plan.too_big:
            more = len(plan.too_big) - 10
            self.alert(_("GitHub refuses files over 100 MB"),
                       "\n".join(plan.too_big[:10]) + (f"\n… (+{more})" if more > 0 else ""))
            return
        if plan.nested:
            self.alert(_("This folder holds other git repositories"),
                       _("Git would leave their files out. Publish them on their own, or remove "
                         "them from this folder first:") + "\n" + "\n".join(plan.nested[:10]))
            return
        if plan.files == 0 and not plan.has_commits:
            self.alert(_("Nothing to upload"), _("“{name}” is empty.").format(name=name))
            return
        repo_name = Adw.EntryRow(title=_("Repository name"), text=suggest_repo_name(name))
        private = Adw.SwitchRow(title=_("Private"), active=True,
                                subtitle=_("Only you and the people you invite can see it"))
        rows = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        rows.append(repo_name)
        rows.append(private)
        files = ngettext("{n} file", "{n} files", plan.files).format(n=plan.files)
        if plan.has_commits:
            body = _("The commits already in this folder go to a new repository on your GitHub "
                     "account. Uncommitted changes stay on this computer.")
        else:
            body = _("{files} ({size}) go to a new repository on your GitHub account. Files that "
                     ".gitignore lists are left out.").format(files=files, size=GLib.format_size(plan.size))
        d = Adw.AlertDialog(heading=_("Publish “{name}” to GitHub?").format(name=name), body=body)
        d.set_extra_child(rows)
        d.add_response("cancel", _("Cancel"))
        d.add_response("publish", _("Publish"))
        d.set_response_appearance("publish", Adw.ResponseAppearance.SUGGESTED)
        d.set_default_response("publish")
        d.set_close_response("cancel")

        def answer(_d, r):
            if r != "publish":
                return
            target = repo_name.get_text().strip()
            if not valid_repo_name(target):
                self.alert(_("Choose another name"),
                           _("A repository name may hold only letters, digits, “.”, “_” and “-”."))
                return
            is_private = private.get_active()

            def done(entry):
                self.toast(_("“{name}” is on GitHub now").format(name=target))
                self.repos.load()
            self.run_task(lambda: self.ws.publish(plan.path, target, is_private, report=self.report), done,
                          label=_("Publishing “{name}” to GitHub").format(name=target))
        d.connect("response", answer)
        d.present(self)

    def on_free(self, path: str) -> None:
        dialogs.confirm(
            self, _("Remove “{name}” from this computer?").format(name=paths.name(path)),
            _("The folder goes to the trash and an empty folder stays in its place. The repo stays in "
              "the tree; Get downloads it again. The repository on GitHub is never touched."),
            [("local", _("Remove From Computer"), "destructive")], lambda _r: self._remove(path, False))

    def _remove(self, path: str, from_tree: bool, force: bool = False) -> None:
        def fail(exc):
            if isinstance(exc, NeedsConfirmation):
                dialogs.confirm(self, _("This would throw away work"), "\n".join(exc.warnings),
                                [("force", _("Move to Trash Anyway"), "destructive")],
                                lambda _r: self._remove(path, from_tree, True))
                return True
            return False
        self.run_task(lambda: self.ws.remove(path, from_tree=from_tree, force=force), fail=fail,
                      label=_("Removing"))

    def on_open(self, path: str) -> None:
        try:
            target = disk.safe_path(self.ws.root, path, allow_final_symlink=True) if path else self.ws.root
        except disk.UnsafePath as exc:
            self.show_error(exc)
            return
        Gtk.FileLauncher.new(Gio.File.new_for_path(str(target))).launch(self, None, None, None)

    # ---- first run, import, export, login ------------------------------

    def on_choose_root(self, *_a) -> None:
        d = Gtk.FileDialog(title=_("Choose Your Projects Folder"), accept_label=_("Use This Folder"))
        d.set_initial_folder(Gio.File.new_for_path(os.path.expanduser("~")))
        d.select_folder(self, None, self._root_chosen)

    def _root_chosen(self, d, res) -> None:
        try:
            root = Path(d.select_folder_finish(res).get_path())
        except GLib.Error:
            return
        try:
            check_root(root)
        except OpError:
            self.alert(_("Choose another folder"),
                       _("Pick a folder for projects inside your home folder, such as Projects. "
                         "The home folder itself and system folders cannot be used."))
            return
        dialogs.choose_included(self, root, lambda excluded: self.run_task(
            lambda: self.ws.init(root, excluded), self._initialized, label=_("Scanning the projects folder")))

    def _initialized(self, _res) -> None:
        self.show_browser()
        n = len(self.ws.tree.entries)
        self.toast(ngettext("{n} repo in the tree", "{n} repos in the tree", n).format(n=n))

    def on_change_root(self) -> None:
        d = Gtk.FileDialog(title=_("Choose the New Projects Folder"), accept_label=_("Use This Folder"))
        current = Path(self.ws.cfg.root) if self.ws.cfg.root else None
        start = current.parent if current else Path(os.path.expanduser("~"))
        d.set_initial_folder(Gio.File.new_for_path(str(start)))
        d.select_folder(self, None, self._new_root_chosen)

    def _new_root_chosen(self, d, res) -> None:
        try:
            root = check_root(Path(d.select_folder_finish(res).get_path()))
        except GLib.Error:
            return
        except OpError:
            self.alert(_("Choose another folder"),
                       _("Pick a folder for projects inside your home folder, such as Projects. "
                         "The home folder itself and system folders cannot be used."))
            return
        if str(root) == self.ws.cfg.root:
            self.toast(_("This is already your projects folder"))
            return

        def mode(r: str) -> None:
            # Folders this machine already keeps out start switched off, so a
            # secrets folder is not read by accident in the new root.
            dialogs.choose_included(self, root, lambda excluded: self._change_root(root, r, excluded),
                                    off=set(self.ws.cfg.exclude))
        dialogs.confirm(
            self, _("Use “{name}” as the projects folder?").format(name=root.name),
            _("Carry the Tree builds today's tree in the new folder: its folders are created, repos "
              "come as empty folders, and repos already there are recognised. Start Over forgets "
              "today's tree and builds a new one from what the new folder holds.\n\nNothing in the "
              "old folder is touched, and a copy of today's tree is kept."),
            [("fresh", _("Start Over"), ""), ("carry", _("Carry the Tree"), "suggested")], mode)

    def _change_root(self, root: Path, mode: str, excluded: list[str]) -> None:
        self.cwd = ""
        if mode == "carry":
            self.run_task(lambda: self.ws.change_root_carry(root, excluded), self._carried,
                          label=_("Changing the projects folder"))
        else:
            self.run_task(lambda: self.ws.change_root_fresh(root, excluded), self._initialized,
                          label=_("Changing the projects folder"))

    def on_import(self) -> None:
        d = Gtk.FileDialog(title=_("Open Tree File"))
        f = Gtk.FileFilter()
        f.set_name(_("Arboretum tree files"))
        f.add_pattern("*.arboretum")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(f)
        d.set_filters(filters)
        d.open(self, None, self._import_chosen)

    def _import_chosen(self, d, res) -> None:
        try:
            path = d.open_finish(res).get_path()
        except GLib.Error:
            return
        self.import_file(path)

    def import_file(self, path: str) -> None:
        if self.ws.cfg.root:
            self.run_task(lambda: self.ws.import_(Path(path)), self._imported,
                          label=_("Opening the tree file"))
            return
        d = Gtk.FileDialog(title=_("Choose the Projects Folder for This Computer"),
                           accept_label=_("Use This Folder"))
        try:
            hint = Tree.loads(Path(path).read_text(encoding="utf-8")).root_hint
        except Exception:
            hint = None
        start = Path(os.path.expanduser(hint)) if hint else None
        if start and start.is_dir():
            d.set_initial_folder(Gio.File.new_for_path(str(start)))
        else:
            d.set_initial_folder(Gio.File.new_for_path(os.path.expanduser("~")))
        d.select_folder(self, None, lambda dd, r: self._import_root(dd, r, path))

    def _import_root(self, d, res, path: str) -> None:
        try:
            root = Path(d.select_folder_finish(res).get_path())
        except GLib.Error:
            return
        try:
            check_root(root)
        except OpError:
            self.alert(_("Choose another folder"),
                       _("Pick a folder for projects inside your home folder, such as Projects. "
                         "The home folder itself and system folders cannot be used."))
            return

        def go(excluded):
            def work():
                self.ws.add_excluded(excluded)
                return self.ws.import_(Path(path), root)
            self.run_task(work, self._imported, label=_("Opening the tree file"))
        dialogs.choose_included(self, root, go)

    def _imported(self, rep) -> None:
        if self.stack.get_visible_child_name() != "main":
            self.show_browser()
        n = len(self.ws.tree.entries)
        self.toast(ngettext("Tree imported: {n} repo", "Tree imported: {n} repos", n).format(n=n))
        self._import_followups(rep)

    def _carried(self, rep) -> None:
        self.toast(_("Projects folder changed to “{name}”").format(name=Path(self.ws.cfg.root).name))
        self._import_followups(rep)

    def _import_followups(self, rep) -> None:
        problems = [f"{c.path}: {_('kept this computer’s version')}" for c in rep.conflicts]
        problems += rep.disk.problems
        if problems:
            self.alert(_("Some items need a look"), "\n".join(problems))
        self._offer_relocations(list(rep.duplicates))

    def _offer_relocations(self, pending: list[tuple[str, str]]) -> None:
        """D31: a repo found elsewhere in the root is moved only if the user says so."""
        if not pending:
            return
        src, dst = pending.pop(0)

        def answer(r):
            if r == "move":
                self.run_task(lambda: self.ws.relocate(src, dst),
                              lambda _x: self._offer_relocations(pending),
                              lambda exc: self._offer_relocations(pending) or False, label=_("Moving"))
            else:
                self._offer_relocations(pending)
        body = _("“{src}” is the repo the tree places at “{dst}”.").format(src=src, dst=dst)
        d = Adw.AlertDialog(heading=_("Move this repo into place?"), body=body)
        d.add_response("leave", _("Leave It"))
        d.add_response("move", _("Move Into Place"))
        d.set_response_appearance("move", Adw.ResponseAppearance.SUGGESTED)
        d.set_close_response("leave")
        d.connect("response", lambda _d, r: answer(r))
        d.present(self)

    def on_export(self) -> None:
        d = Gtk.FileDialog(title=_("Export Tree File"), initial_name="projects.arboretum")
        d.save(self, None, self._export_chosen)

    def _export_chosen(self, d, res) -> None:
        try:
            path = d.save_finish(res).get_path()
        except GLib.Error:
            return
        self.run_task(lambda: self.ws.export(Path(path)),
                      lambda out: self.toast(_("Tree saved to {path}").format(path=out)))

    def on_login(self) -> None:
        def success(user):
            self.toast(_("Logged in to GitHub as {login}").format(login=user.login))
            self.repos.load()
        dialogs.LoginDialog(self.ws, success).present(self)

    def _tick(self) -> bool:
        """Every minute: run whatever is due (D63). Busy with something else:
        the next minute tries again."""
        if self.busy or not self.ws.cfg.root:
            return GLib.SOURCE_CONTINUE
        now = time.monotonic()
        check, sync = due(now, self._last_check, self._last_sync,
                          self.ws.cfg.check_interval_minutes, self.ws.cfg.sync_interval_minutes)
        if check:
            self._last_check = now
        if sync:
            self._last_sync = now
        if check or sync:
            self._background(check, sync)
        return GLib.SOURCE_CONTINUE

    def _background(self, check: bool, sync: bool) -> None:
        """Look at the remotes and/or run the automatic sync (D33, D54, D60).
        When both are due, repos with automatic sync are only synced: the
        sync fetches anyway. With the window closed, problems and newly
        arrived commits become one notification each, not one every time."""
        def work(c):
            results = []
            if check:
                results += self.ws.check(skip_auto=sync, report=self.report, cancel=c)
            if sync:
                results += self.ws.sync(auto=True, report=self.report, cancel=c)
            return results, tally(self.ws.repo_statuses(""), "")["incoming"]

        def done(res):
            results, incoming = res
            fresh = [p for p in incoming if p not in self._incoming_seen]
            self._incoming_seen = set(incoming)
            bad = [r for r in results if engine.needs_look(r.outcome, r.message)]
            if not self.get_visible():
                if fresh:
                    note = Gio.Notification.new(ngettext("New commits in {n} repo",
                                                         "New commits in {n} repos",
                                                         len(fresh)).format(n=len(fresh)))
                    note.set_body("\n".join(fresh[:5]))
                    self.get_application().send_notification("incoming", note)
                # Once per problem, not every interval while it lasts.
                new = [r for r in bad if (r.path, r.message) not in self._notified]
                self._notified = {(r.path, r.message) for r in bad}
                if new:
                    note = Gio.Notification.new(ngettext(
                        "{n} repo needs attention", "{n} repos need attention", len(new)).format(n=len(new)))
                    note.set_body("\n".join(f"{r.path}: {r.message}" for r in new[:5]))
                    self.get_application().send_notification("sync-problems", note)
                return
            self._notified = {(r.path, r.message) for r in bad}
            if bad:
                toast = Adw.Toast(title=ngettext("{n} repo needs attention", "{n} repos need attention",
                                                 len(bad)).format(n=len(bad)),
                                  button_label=_("Details"), timeout=0)
                toast.connect("button-clicked", lambda *_a: self.report_results(bad, "sync"))
                self.toasts.add_toast(toast)
        if any(self.ws.downloaded(e) for e in self.ws.entries("")):
            c = progress.Cancel()
            self.run_task(lambda: work(c), done, quiet=True, cancel=c, silent=True,
                          label=_("Checking remotes") if check else _("Syncing"))

    # ---- debugging (screenshots for Claude's checks) -------------------

    def _debug_hooks(self) -> None:
        out = os.environ.get("ARBORETUM_SNAPSHOT")
        if not out:
            return
        # Headless displays may never tick the frame clock: no animations.
        Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
        if os.environ.get("ARBORETUM_START") and self.ws.cfg.root:
            self.navigate(os.environ["ARBORETUM_START"])
        if os.environ.get("ARBORETUM_SIDEBAR"):
            self.repos_btn.set_active(True)
        if os.environ.get("ARBORETUM_TERMINAL") and self.term is not None:
            self.term_btn.set_active(True)
        if os.environ.get("ARBORETUM_SYNC_MENU"):
            GLib.timeout_add(600, lambda: self.sync_here_btn.popup() and False)
        if os.environ.get("ARBORETUM_MAIN_MENU"):
            GLib.timeout_add(600, lambda: self.menu_btn.popup() and False)
        if (sel := os.environ.get("ARBORETUM_SELECT")) in self.rows:
            self.select_item(sel)
        action = os.environ.get("ARBORETUM_ACTION")
        if action:
            name, _sep, arg = action.partition(":")
            def fire():
                ok = self.activate_action(name, GLib.Variant.new_string(arg) if arg else None)
                if not ok:
                    print(f"debug action {name} not found", file=sys.stderr)
                return GLib.SOURCE_REMOVE
            GLib.timeout_add(600, fire)
        delay = int(os.environ.get("ARBORETUM_SNAPSHOT_DELAY", "2500"))
        GLib.timeout_add(delay, self._snapshot, out)

    def _snapshot(self, out: str) -> bool:
        # Headless broadway may not run layout for widgets added late
        # (dialogs): allocate by hand, twice, then draw.
        w, h = self.get_width(), self.get_height()
        self.allocate(w, h, -1, None)
        GLib.timeout_add(300, self._draw, out)
        return GLib.SOURCE_REMOVE

    def _draw(self, out: str) -> bool:
        w, h = self.get_width(), self.get_height()
        self.allocate(w, h, -1, None)
        self._render(self, w, h, out)
        # A popover is a surface of its own and missing from the window's image.
        for pop in (self.overview_pop, self.sync_here_btn.get_popover(), self.menu_btn.get_popover()):
            if pop is not None and pop.get_visible():
                self._render(pop, pop.get_width(), pop.get_height(),
                             out.removesuffix(".png") + "-popover.png")
        self.get_application().quit()
        return GLib.SOURCE_REMOVE

    def _render(self, widget: Gtk.Widget, w: int, h: int, out: str) -> None:
        snap = Gtk.Snapshot()
        Gtk.WidgetPaintable.new(widget).snapshot(snap, w, h)
        node = snap.to_node()
        if node is not None and w > 0 and h > 0:
            rect = Graphene.Rect().init(0, 0, w, h)
            self.get_renderer().render_texture(node, rect).save_to_png(out)


def Gdk_rect(x: float, y: float):
    from gi.repository import Gdk
    r = Gdk.Rectangle()
    r.x, r.y, r.width, r.height = int(x), int(y), 1, 1
    return r
