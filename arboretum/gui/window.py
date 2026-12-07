"""Main window: a file manager over the root (D21, D22) with the repos panel
(D23) and per-folder sync actions (D24)."""

from __future__ import annotations

import os
import sys
import threading
import traceback
from pathlib import Path

import gi

gi.require_version("Graphene", "1.0")
from gi.repository import Adw, Gio, GLib, Graphene, Gtk, Pango  # noqa: E402

from arboretum import autostart, browse, disk, engine, gitops, paths  # noqa: E402
from arboretum.browse import Item, Kind  # noqa: E402
from arboretum.disk import DiskState  # noqa: E402
from arboretum.gui import dialogs, labels, terminal  # noqa: E402
from arboretum.gui.i18n import _, ngettext  # noqa: E402
from arboretum.gui.repos import ReposPanel  # noqa: E402
from arboretum.levels import MANUAL, Level  # noqa: E402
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
        self._switching_panel = False
        self._told_background = False
        self.connect("close-request", self._on_close)
        self._build()
        self._actions(app)
        if self.ws.cfg.root:
            self.show_browser()
        else:
            self.stack.set_visible_child_name("welcome")
        self._debug_hooks()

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
        self.split = Adw.OverlaySplitView(sidebar_position=Gtk.PackType.END, show_sidebar=False)
        # One place on the right, two panels: the repos or a terminal, never
        # both (maintainer, D49).
        self.repos = ReposPanel(self)
        self.term = terminal.TerminalPanel(self) if terminal.AVAILABLE else None
        self.side = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE)
        self.side.add_named(self.repos.view, "repos")
        if self.term is not None:
            self.side.add_named(self.term.view, "terminal")
        self.split.set_sidebar(self.side)
        self.split.set_content(self._build_browser())
        self.split.connect("notify::show-sidebar", self._sidebar_toggled)
        self.stack.add_named(self.split, "main")

    def _build_status(self) -> Gtk.Widget:
        """Bottom bar of a running task: what it is, what it is doing now, how
        far it got (D47). The maintainer saw only a spinner and could not tell."""
        bar = Gtk.Box(spacing=12, css_classes=["taskbar"])
        self.status_title = Gtk.Label(css_classes=["heading"], xalign=0)
        self.status_detail = Gtk.Label(css_classes=["dim-label"], xalign=0, hexpand=True,
                                       ellipsize=Pango.EllipsizeMode.MIDDLE)
        self.status_bar = Gtk.ProgressBar(valign=Gtk.Align.CENTER, width_request=240, pulse_step=0.08)
        self.status_pct = Gtk.Label(css_classes=["numeric"], width_chars=5, xalign=1)
        for w in (Adw.Spinner(), self.status_title, self.status_detail, self.status_bar, self.status_pct):
            bar.append(w)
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
        here = Gio.Menu()
        here.append(_("Refresh"), "win.refresh")
        here.append(_("Open in Files"), "win.open-here")
        menu.append_section(None, here)
        tree = Gio.Menu()
        tree.append(_("Change Projects Folder…"), "win.change-root")
        tree.append(_("Import Tree File…"), "win.import")
        tree.append(_("Export Tree File…"), "win.export")
        tree.append(_("Log In to GitHub…"), "win.login")
        menu.append_section(None, tree)
        app = Gio.Menu()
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
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=about))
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
        header = Adw.HeaderBar()
        header.pack_start(Gtk.Button(icon_name="folder-new-symbolic", tooltip_text=_("New Folder"),
                                     action_name="win.new-folder"))
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=self._main_menu(),
                                       primary=True, tooltip_text=_("Main Menu")))
        self.repos_btn = Gtk.ToggleButton(child=Adw.ButtonContent(
            icon_name="view-list-bullet-symbolic", label=_("Repos")),
            tooltip_text=_("Your GitHub repos"))
        self.term_btn = Gtk.ToggleButton(child=Adw.ButtonContent(
            icon_name="utilities-terminal-symbolic", label=_("Terminal")),
            tooltip_text=_("A terminal in the selected repo"), visible=self.term is not None)
        self._panel_btns = {"repos": self.repos_btn, "terminal": self.term_btn}
        for name, btn in self._panel_btns.items():
            btn.connect("toggled", self._panel_toggled, name)
        header.pack_end(self.repos_btn)
        header.pack_end(self.term_btn)
        view.add_top_bar(header)

        # Address row: the maintainer missed the path when it sat in the header
        # looking like a window title, so it gets a row of its own that stays
        # put while the list scrolls.
        self.address = Gtk.Box(spacing=2, valign=Gtk.Align.CENTER)
        self.address_scroll = Gtk.ScrolledWindow(
            child=self.address, hexpand=True, propagate_natural_height=True,
            hscrollbar_policy=Gtk.PolicyType.EXTERNAL, vscrollbar_policy=Gtk.PolicyType.NEVER)
        frame = Gtk.Box(spacing=4, css_classes=["addressbar"])
        frame.append(Gtk.Button(icon_name="go-up-symbolic", tooltip_text=_("Parent Folder"),
                                action_name="win.go-up", css_classes=["flat"]))
        frame.append(self.address_scroll)
        view.add_top_bar(Adw.Clamp(maximum_size=980, child=frame, margin_start=12, margin_end=12,
                                   margin_top=6))

        # Folder bar: where we are, its sync level, and what can be done here.
        # The sync settings sit in the bar itself as two drop-downs (the
        # maintainer found the settings dialog one click too far).
        self.bar = Gtk.Box(spacing=6, margin_bottom=12)
        self._filling_bar = False
        self._bar_choices = None
        self.level_dd = self._dropdown()
        self.trigger_dd = self._dropdown()
        self.bar.append(self.level_dd)
        self.bar.append(self.trigger_dd)
        self.bar_label = Gtk.Label(xalign=0, hexpand=True, wrap=True, css_classes=["dim-label"],
                                   margin_start=6)
        self.bar.append(self.bar_label)
        self.get_here_btn = Gtk.Button(label=_("Get All"), action_name="win.get-here")
        self.sync_here_btn = Gtk.Button(label=_("Sync Now"), action_name="win.sync-here")
        for b in (self.get_here_btn, self.sync_here_btn):
            self.bar.append(b)

        self.list = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.SINGLE,
                                activate_on_single_click=False, valign=Gtk.Align.START)
        self.list.connect("row-activated", self.on_row_activated)
        self.list.connect("row-selected", lambda *_a: self._selection_changed())
        self.empty = Adw.StatusPage(icon_name="folder-symbolic", vexpand=True)
        self.empty_get = Gtk.Button(label=_("Get"), halign=Gtk.Align.CENTER,
                                    css_classes=["pill", "suggested-action"], action_name="win.get-here")
        self.empty.set_child(self.empty_get)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(self.bar)
        box.append(self.list)
        box.append(self.empty)
        clamp = Adw.Clamp(maximum_size=980, child=box, margin_top=12, margin_bottom=24,
                          margin_start=12, margin_end=12)
        view.set_content(Gtk.ScrolledWindow(child=clamp, vexpand=True,
                                            hscrollbar_policy=Gtk.PolicyType.NEVER))
        return view

    # ---- actions -------------------------------------------------------

    def _actions(self, app: Adw.Application) -> None:
        with_path = {"get": self.on_get, "free": self.on_free, "publish": self.on_publish,
                     "sync": self.on_sync, "level": self.on_level,
                     "rename": self.on_rename, "remove": self.on_remove, "open": self.on_open,
                     "go": self.navigate}
        for name, fn in with_path.items():
            a = Gio.SimpleAction.new(name, GLib.VariantType.new("s"))
            a.connect("activate", lambda _a, v, fn=fn: fn(v.get_string()))
            self.add_action(a)
        plain = {"go-up": self.go_up, "new-folder": self.on_new_folder,
                 "get-here": lambda: self.on_get(self.cwd), "sync-here": lambda: self.on_sync(self.cwd),
                 "level-here": lambda: self.on_level(self.cwd),
                 "open-here": lambda: self.on_open(self.cwd), "refresh": self.on_refresh,
                 "import": self.on_import, "export": self.on_export, "login": self.on_login,
                 "change-root": self.on_change_root,
                 "rename-selected": lambda: self._on_selected(self.on_rename)}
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
            return False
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

    def run_task(self, fn, done=None, fail=None, quiet: bool = False, label: str | None = None) -> None:
        """Run workspace work off the UI thread, one task at a time. *fn* may
        pass self.report to the workspace to fill the bottom bar."""
        if self.busy:
            if not quiet:
                self.toast(_("Wait until the current task is finished"))
            return
        self.busy = True
        self.status_title.set_text(label or _("Working…"))
        self.status_detail.set_text("")
        self._set_fraction(None)
        # Quick tasks finish before the bar shows, so it does not flicker.
        self._status_timer = GLib.timeout_add(400, self._show_status)

        def work():
            try:
                res, exc = fn(), None
            except Exception as e:      # reported in the UI thread
                res, exc = None, e
            GLib.idle_add(self._task_done, res, exc, done, fail)
        threading.Thread(target=work, daemon=True).start()

    def _task_done(self, res, exc, done, fail) -> bool:
        self.busy = False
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
        if bad:
            body = "\n".join(f"{r.path}: {r.message}" for r in bad)
            heading = ngettext("{n} repo needs attention", "{n} repos need attention",
                               len(bad)).format(n=len(bad))
            if any(r.message.endswith("login to the remote failed") for r in bad):
                dialogs.confirm(self, heading, body, [("login", _("Log In…"), "suggested")],
                                lambda _r: self.on_login())
            else:
                self.alert(heading, body)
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
        if not self._timer and not os.environ.get("ARBORETUM_SNAPSHOT"):
            self._auto_sync()
            self._timer = GLib.timeout_add_seconds(
                max(1, self.ws.cfg.sync_interval_minutes) * 60, self._auto_sync)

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
        sel = self.list.get_selected_row()
        keep = sel.item.path if sel is not None else None
        self.list.remove_all()
        self.rows = {}
        for item in items:
            row = self._row(item)
            self.rows[item.path] = row
            self.list.append(row)
        if keep in self.rows:
            self.list.select_row(self.rows[keep])
        self._update_pathbar()
        self._update_bar(bool(items))
        self._selection_changed()
        if self.term is not None:
            self.term.prune()
        self._token += 1
        self._load_details(self._token, items)

    def on_refresh(self) -> None:
        self.run_task(self.ws.scan, lambda res: res[0].added and self.toast(
            ngettext("{n} new repo found", "{n} new repos found", len(res[0].added))
            .format(n=len(res[0].added))), label=_("Scanning the projects folder"))

    def _update_pathbar(self) -> None:
        while (child := self.address.get_first_child()) is not None:
            self.address.remove(child)
        parts = self.cwd.split("/") if self.cwd else []
        crumbs = [("", Path(self.ws.root).name)] + [("/".join(parts[:i + 1]), p) for i, p in enumerate(parts)]
        for i, (rel, name) in enumerate(crumbs):
            if i:
                self.address.append(Gtk.Image(icon_name="go-next-symbolic", css_classes=["crumb-sep"]))
            icon = ("user-home-symbolic" if i == 0
                    else "folder-remote-symbolic" if rel in self.ws.tree.entries else None)
            # Not Adw.ButtonContent: outside a button it trips a GTK critical.
            content = Gtk.Box(spacing=6)
            if icon:
                content.append(Gtk.Image(icon_name=icon))
            content.append(Gtk.Label(label=name))
            if i == len(crumbs) - 1:
                # Where we are: plain text, not a button, so it reads as "here".
                content.add_css_class("crumb-here")
                self.address.append(content)
            else:
                self.address.append(Gtk.Button(child=content, css_classes=["flat"], action_name="win.go",
                                               action_target=GLib.Variant.new_string(rel),
                                               tooltip_text=rel or self.ws.root))
        self._enable("go-up", bool(self.cwd))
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
        self.bar.set_visible(in_tree)
        self.get_here_btn.set_visible(entry is None and in_tree)
        self.sync_here_btn.set_visible(in_tree)
        if in_tree:
            self._fill_levels()
            self.bar_label.set_label(labels.subtitle(self.items_for(cwd)) if entry is not None else "")
        placeholder = state in (DiskState.PLACEHOLDER, DiskState.MISSING)
        inside_unfetched = holder is not None and disk.probe(ws.root, holder) != DiskState.FETCHED
        self._enable("new-folder", not inside_unfetched)
        self.list.set_visible(has_items)
        self.empty.set_visible(not has_items)
        self.empty_get.set_visible(placeholder)
        if placeholder:
            self.empty.set_icon_name("folder-remote-symbolic")
            self.empty.set_title(_("Not downloaded yet"))
            self.empty.set_description(_("This repo has a place in the tree. Get downloads it now."))
        else:
            self.empty.set_icon_name("folder-symbolic")
            self.empty.set_title(_("Empty folder"))
            self.empty.set_description(
                _("Create folders, or open Repos and place your GitHub repos here.")
                if holder is None else "")

    def _dropdown(self) -> Gtk.DropDown:
        def setup(label_args):
            f = Gtk.SignalListItemFactory()
            f.connect("setup", lambda _f, li: li.set_child(Gtk.Label(xalign=0, **label_args)))
            f.connect("bind", lambda _f, li: li.get_child().set_label(li.get_item().get_string()))
            return f
        # The button text is cut short so the bar fits beside the repos
        # panel; the open list shows the full names.
        dd = Gtk.DropDown(valign=Gtk.Align.CENTER,
                          factory=setup({"ellipsize": Pango.EllipsizeMode.END, "max_width_chars": 22}),
                          list_factory=setup({}))
        dd.connect("notify::selected", self._on_bar_setting)
        return dd

    def _fill_levels(self) -> None:
        ch = self._bar_choices = dialogs.level_choices(self.ws, self.cwd)
        eff = self.ws.effective(self.cwd)
        self._filling_bar = True
        try:
            self.level_dd.set_model(Gtk.StringList.new(ch.levels))
            self.level_dd.set_selected(ch.level)
            self.trigger_dd.set_model(Gtk.StringList.new(ch.triggers))
            self.trigger_dd.set_selected(ch.trigger)
        finally:
            self._filling_bar = False
        self.level_dd.set_tooltip_text(_("Sync level") + ": " + labels.level_help(eff.level))
        # The trigger means nothing for Free: nothing runs by itself (D44).
        free = eff.level == Level.FREE
        self.trigger_dd.set_sensitive(not free)
        self.trigger_dd.set_tooltip_text(
            _("Not used at “{level}”").format(level=labels.level_name(Level.FREE)) if free
            else _("When") + ": " + dialogs.when_help(self.ws, eff.trigger))

    def _on_bar_setting(self, *_a) -> None:
        if self._filling_bar or self._bar_choices is None:
            return
        path, ch = self.cwd, self._bar_choices
        lv, tr = dialogs.chosen_setting(self.level_dd.get_selected(), self.trigger_dd.get_selected())
        new = Level.parse(lv) if lv else ch.base_level
        if new >= Level.SYNC and new > self.ws.effective(path).level:
            # Pushing (and auto commit) should not start from a slip of the mouse.
            dialogs.confirm(
                self, _("Turn on “{level}”?").format(level=labels.level_name(new)),
                labels.level_help(new) + "\n\n" + _("Applies to this item and to everything inside it "
                                                     "that has no setting of its own. Only this "
                                                     "computer is affected."),
                [("on", _("Turn On"), "suggested")],
                lambda _r: self._save_level(path, lv, tr), on_cancel=self._fill_levels)
        else:
            self._save_level(path, lv, tr)

    def _save_level(self, path: str, level: str | None, trigger: str | None) -> None:
        if self.busy:
            self.toast(_("Wait until the current task is finished"))
            self._fill_levels()
            return

        def work():
            self.ws.set_level(path, clear=True)
            if level or trigger:
                self.ws.set_level(path, level, trigger)
        self.run_task(work, lambda _r: self.toast(_("Sync settings saved")), label=_("Saving sync settings"))

    def items_for(self, rel: str) -> Item:
        e = self.ws.tree.entries[rel]
        return Item(paths.name(rel), rel, Kind.REPO, state=disk.probe(self.ws.root, e))

    def _row(self, item: Item) -> Adw.ActionRow:
        row = Adw.ActionRow(title=item.name, subtitle=labels.subtitle(item), activatable=True,
                            use_markup=False)
        row.add_prefix(Gtk.Image(icon_name=labels.icon(item)))
        eff = item.level
        if eff and (item.explicit or eff.level > Level.FREE):
            text = labels.level_name(eff.level)
            if eff.level > Level.FREE and eff.trigger == MANUAL:
                text += " · " + labels.trigger_name(MANUAL)
            row.add_suffix(Gtk.Label(label=text, valign=Gtk.Align.CENTER, css_classes=["caption", "badge"]))
        last = item.last
        if last and last.get("outcome") in (engine.ATTENTION, engine.ERROR):
            row.add_suffix(Gtk.Image(icon_name="dialog-warning-symbolic", tooltip_text=last.get("message")))
        if item.kind == Kind.REPO and item.state in (DiskState.PLACEHOLDER, DiskState.MISSING):
            row.add_suffix(Gtk.Button(label=_("Get"), valign=Gtk.Align.CENTER, action_name="win.get",
                                      action_target=GLib.Variant.new_string(item.path)))
        elif item.kind == Kind.REPO and item.state == DiskState.FETCHED:
            # Get's counterpart once downloaded (maintainer, 2026-12-06).
            row.add_suffix(Gtk.Button(label=_("Remove From Computer"), valign=Gtk.Align.CENTER,
                                      action_name="win.free",
                                      action_target=GLib.Variant.new_string(item.path)))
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
        first, second = Gio.Menu(), Gio.Menu()
        if item.kind == Kind.REPO:
            if item.state in (DiskState.PLACEHOLDER, DiskState.MISSING):
                add(first, _("Get"), "win.get")
            if item.state == DiskState.FETCHED:
                add(first, _("Sync Now"), "win.sync")
                add(first, _("Open in Files"), "win.open")
            add(first, _("Sync Settings…"), "win.level")
        elif item.kind == Kind.FOLDER:
            add(first, _("Get All"), "win.get")
            add(first, _("Sync Now"), "win.sync")
            add(first, _("Sync Settings…"), "win.level")
            add(first, _("Open in Files"), "win.open")
        elif item.kind in (Kind.FILE, Kind.LINK):
            add(first, _("Open"), "win.open")
        else:
            add(first, _("Open in Files"), "win.open")
        if (item.kind in (Kind.FOLDER, Kind.PROJECT, Kind.LOOSE_REPO, Kind.DIR) and not item.repos
                and self.ws.tree.entry_containing(item.path) is None):
            add(first, _("Publish to GitHub…"), "win.publish")
        if item.state != DiskState.MISSING:
            add(second, _("Rename…"), "win.rename")
        add(second, _("Remove…") if item.in_tree else _("Move to Trash…"), "win.remove")
        menu = Gio.Menu()
        menu.append_section(None, first)
        menu.append_section(None, second)
        return menu

    def _load_details(self, token: int, items: list[Item]) -> None:
        """git status of downloaded repos, read off the UI thread."""
        fetched = [i.path for i in items if i.kind == Kind.REPO and i.state == DiskState.FETCHED]
        if not fetched:
            return
        root = self.ws.root

        def work():
            out = {}
            for p in fetched:
                try:
                    out[p] = labels.repo_detail(gitops.status(root / p))
                except gitops.GitError:
                    pass
            GLib.idle_add(apply, out)

        def apply(out):
            if token == self._token:
                for p, text in out.items():
                    if p in self.rows:
                        self.rows[p].set_subtitle(text)
            return GLib.SOURCE_REMOVE
        threading.Thread(target=work, daemon=True).start()

    def on_row_activated(self, _list, row) -> None:
        item = row.item
        if item.enterable:
            self.navigate(item.path)
        elif item.kind in (Kind.FILE, Kind.LINK):
            self.on_open(item.path)

    def place_target(self) -> str:
        # The repos panel asks before the list exists.
        row = self.list.get_selected_row() if hasattr(self, "list") else None
        return browse.place_target(self.cwd, row.item if row is not None else None)

    def display_path(self, rel: str) -> str:
        # Built before the first-run dialog has picked a root, so no root is normal here.
        head = [Path(self.ws.cfg.root).name] if self.ws.cfg.root else []
        return " › ".join(head + (rel.split("/") if rel else []))

    def _on_selected(self, fn) -> None:
        row = self.list.get_selected_row()
        if row is not None:
            fn(row.item.path)

    def _selection_changed(self) -> None:
        self.repos.update_button()
        if self.term is not None:
            row = self.list.get_selected_row()
            self.term.follow(browse.terminal_target(
                self.cwd, row.item if row is not None else None, self.ws.tree.entry_containing))

    # Panel widths: the repos list reads fine narrow, a shell needs room.
    _PANEL_SIZE = {"repos": (320, 420, 0.33), "terminal": (420, 900, 0.5)}

    def _panel_toggled(self, btn, name: str) -> None:
        if self._switching_panel:
            return
        self._switching_panel = True
        try:
            if btn.get_active():
                for other, b in self._panel_btns.items():
                    if other != name:
                        b.set_active(False)
                lo, hi, frac = self._PANEL_SIZE[name]
                self.split.set_min_sidebar_width(lo)
                self.split.set_max_sidebar_width(hi)
                self.split.set_sidebar_width_fraction(frac)
                self.side.set_visible_child_name(name)
                self.split.set_show_sidebar(True)
            else:
                self.split.set_show_sidebar(False)
        finally:
            self._switching_panel = False
        self._sidebar_toggled()

    def _sidebar_toggled(self, *_a) -> None:
        shown = self.split.get_show_sidebar()
        if not shown and not self._switching_panel:
            # Closed from outside the buttons (overlay mode: a click beside it).
            self._switching_panel = True
            for b in self._panel_btns.values():
                b.set_active(False)
            self._switching_panel = False
        page = self.side.get_visible_child_name()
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
        run = lambda *_a: self.run_task(lambda: self.ws.get([path], report=self.report),  # noqa: E731
                                        lambda res: self.report_results(res, "get"),
                                        label=_("Downloading"))
        if n > CONFIRM_GET_ABOVE:
            dialogs.confirm(self, ngettext("Download {n} repo?", "Download {n} repos?", n).format(n=n),
                            _("Every repo below this folder that is not downloaded yet is cloned now."),
                            [("go", _("Download"), "suggested")], run)
        elif n == 0:
            self.toast(_("Everything here is downloaded already"))
        else:
            run()

    def on_sync(self, path: str) -> None:
        run = lambda *_a: self.run_task(lambda: self.ws.sync([path], report=self.report),  # noqa: E731
                                        lambda res: self.report_results(res, "sync"),
                                        label=_("Syncing"))
        if path in self.ws.tree.entries:
            run()
            return
        if self._count(path) == 0:
            self.toast(_("No repos here"))
            return
        # D48: only what is on this computer; Get All downloads the rest.
        n = sum(1 for e in self.ws.entries(path) if self.ws.downloaded(e))
        if n == 0:
            self.toast(_("No downloaded repos here; use Get All to download them"))
            return
        dialogs.confirm(
            self, ngettext("Sync {n} downloaded repo now?", "Sync {n} downloaded repos now?",
                           n).format(n=n),
            _("New commits are pulled and your commits are pushed. Repos that are not downloaded "
              "are left alone. Nothing is ever force-pushed; where work conflicts, nothing changes "
              "and you are told."),
            [("go", _("Sync Now"), "suggested")], run)

    def on_level(self, path: str) -> None:
        dialogs.level_dialog(self, self.ws, path, lambda lv, tr: self._save_level(path, lv, tr))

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

    def _auto_sync(self) -> bool:
        """D33/D34: entries with an automatic trigger, at start and on a timer."""
        def done(results):
            bad = [r for r in results if r.outcome in (engine.ATTENTION, engine.ERROR)]
            if bad:
                toast = Adw.Toast(title=ngettext("{n} repo needs attention", "{n} repos need attention",
                                                 len(bad)).format(n=len(bad)),
                                  button_label=_("Details"), timeout=0)
                toast.connect("button-clicked", lambda *_a: self.report_results(bad, "sync"))
                self.toasts.add_toast(toast)
        if any(self.ws.effective(e.path).level > Level.FREE for e in self.ws.entries("")):
            self.run_task(lambda: self.ws.sync(auto=True, report=self.report), done, quiet=True,
                          label=_("Syncing in the background"))
        return GLib.SOURCE_CONTINUE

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
        if os.environ.get("ARBORETUM_TERMINAL"):
            self.term_btn.set_active(True)
        if (sel := os.environ.get("ARBORETUM_SELECT")) in self.rows:
            self.list.select_row(self.rows[sel])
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
        snap = Gtk.Snapshot()
        Gtk.WidgetPaintable.new(self).snapshot(snap, w, h)
        node = snap.to_node()
        if node is not None:
            rect = Graphene.Rect().init(0, 0, w, h)
            self.get_renderer().render_texture(node, rect).save_to_png(out)
        self.get_application().quit()
        return GLib.SOURCE_REMOVE


def Gdk_rect(x: float, y: float):
    from gi.repository import Gdk
    r = Gdk.Rectangle()
    r.x, r.y, r.width, r.height = int(x), int(y), 1, 1
    return r
