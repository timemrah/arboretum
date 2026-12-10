"""The repos side panel (D23, D36): the user's GitHub repos, placed with one
click into the folder selected in the list, or else the folder on screen."""

from __future__ import annotations

import threading

from gi.repository import Adw, Gio, GLib, Gtk, Pango

from arboretum import browse, paths
from arboretum.gui.i18n import _, ngettext
from arboretum.workspace import OpError, RepoRow


class ReposPanel:
    """Owns an Adw.ToolbarView (a final type, so not subclassed): `view`."""

    def __init__(self, win):
        self.view = Adw.ToolbarView()
        self.win = win
        self.rows: list[Adw.ActionRow] = []
        self.loaded = False
        self.loading = False

        header = Adw.HeaderBar()
        self.title = Adw.WindowTitle(title="GitHub")
        header.set_title_widget(self.title)
        refresh = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text=_("Reload"))
        refresh.connect("clicked", lambda *_a: self.load())
        header.pack_start(refresh)
        menu = Gio.Menu()
        menu.append(_("Show Forks"), "win.show-forks")
        menu.append(_("Show Archived"), "win.show-archived")
        header.pack_end(Gtk.MenuButton(icon_name="view-more-symbolic", menu_model=menu,
                                       tooltip_text=_("Filter")))
        self.view.add_top_bar(header)

        # The same 12 px inset as the main side (D79).
        self.search = Gtk.SearchEntry(placeholder_text=_("Search repos"), margin_start=12,
                                      margin_end=12, margin_bottom=6)
        self.search.connect("search-changed", lambda *_a: self.list.invalidate_filter())
        self.view.add_top_bar(self.search)

        # Placed / not placed filter (maintainer, 2026-12-06); counts are set
        # in remark() because placing changes them.
        self.show = Adw.ToggleGroup(margin_start=12, margin_end=12, margin_bottom=6)
        self.toggles = {}
        for name in ("all", "unplaced", "placed"):
            self.toggles[name] = Adw.Toggle(name=name)
            self.show.add(self.toggles[name])
        self.show.set_active_name("all")
        self.show.connect("notify::active-name", lambda *_a: self.list.invalidate_filter())
        self.view.add_top_bar(self.show)
        self._label_toggles()

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        spinner = Adw.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                              width_request=32, height_request=32)
        self.stack.add_named(spinner, "loading")
        login_btn = Gtk.Button(label=_("Log In…"), halign=Gtk.Align.CENTER,
                               css_classes=["pill", "suggested-action"], action_name="win.login")
        self.stack.add_named(Adw.StatusPage(
            icon_name="avatar-default-symbolic", title=_("Not logged in"),
            description=_("Log in to GitHub to see your repos and place them in folders."),
            child=login_btn, css_classes=["compact"]), "login")
        retry = Gtk.Button(label=_("Try Again"), halign=Gtk.Align.CENTER, css_classes=["pill"])
        retry.connect("clicked", lambda *_a: self.load())
        self.error_page = Adw.StatusPage(icon_name="network-error-symbolic",
                                         title=_("Could not load repos"), child=retry,
                                         css_classes=["compact"])
        self.stack.add_named(self.error_page, "error")
        self.stack.add_named(Adw.StatusPage(icon_name="folder-remote-symbolic", title=_("No repos"),
                                            css_classes=["compact"]), "empty")
        self.list = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE,
                                valign=Gtk.Align.START, margin_start=12, margin_end=12,
                                margin_top=6, margin_bottom=12)
        self.list.set_filter_func(self._filter)
        self.stack.add_named(Gtk.ScrolledWindow(child=self.list, vexpand=True,
                                                hscrollbar_policy=Gtk.PolicyType.NEVER), "list")
        self.view.set_content(self.stack)

        # Where the repos go: the folder selected in the list, else the one
        # on screen. Shown above the button so a single click on a folder
        # visibly retargets it.
        self.target_label = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.START,
                                      css_classes=["dim-label", "caption"])
        self.target_clear = Gtk.Button(icon_name="window-close-symbolic", valign=Gtk.Align.CENTER,
                                       css_classes=["flat", "circular"],
                                       tooltip_text=_("Place into the open folder instead"))
        self.target_clear.connect("clicked", lambda *_a: self.win.unselect_rows())
        target = Gtk.Box(spacing=6)
        target.append(Gtk.Image(icon_name="folder-symbolic", css_classes=["dim-label"]))
        target.append(self.target_label)
        target.append(self.target_clear)
        self.place_btn = Gtk.Button(css_classes=["suggested-action"])
        self.place_btn.connect("clicked", self._place)
        bottom = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_start=12, margin_end=12,
                         margin_top=6, margin_bottom=12)
        bottom.append(target)
        bottom.append(self.place_btn)
        self.view.add_bottom_bar(bottom)
        self.update_button()

    # ---- loading -------------------------------------------------------

    def ensure_loaded(self) -> None:
        if not self.loaded:
            self.load()

    def load(self) -> None:
        """The last list at once, then GitHub's in the background (D57): on a
        slow line the panel used to stay on a spinner for over a minute."""
        if self.loading:
            return
        self.loading = True
        forks = self.win.flag("show-forks")
        archived = self.win.flag("show-archived")
        cached = self.win.ws.cached_repos(forks=forks, archived=archived)
        if cached is not None:
            self._show(cached, final=False)
        elif not self.rows:
            self.stack.set_visible_child_name("loading")
        self.title.set_subtitle(_("Updating…"))

        def work():
            try:
                if self.win.ws.auth.credential() is None:
                    GLib.idle_add(self._show_login)
                    return
                rows = self.win.ws.repos(forks=forks, archived=archived)
            except Exception as exc:
                GLib.idle_add(self._show_error, str(exc))
                return
            GLib.idle_add(self._show, rows)
        threading.Thread(target=work, daemon=True).start()

    def _show_login(self) -> bool:
        self.loading = False
        self.title.set_subtitle("")
        self.list.remove_all()
        self.rows = []
        self.stack.set_visible_child_name("login")
        return GLib.SOURCE_REMOVE

    def _show_error(self, text: str) -> bool:
        self.loading = False
        if self.rows:
            # Keep the list on screen; it is only not the newest.
            self.title.set_subtitle(_("Could not update"))
            self.title.set_tooltip_text(text)
            return GLib.SOURCE_REMOVE
        self.title.set_subtitle("")
        self.error_page.set_description(text)
        self.stack.set_visible_child_name("error")
        return GLib.SOURCE_REMOVE

    def _show(self, data: list[RepoRow], final: bool = True) -> bool:
        if final:
            self.loading = False
            self.loaded = True
            self.title.set_subtitle("")
            self.title.set_tooltip_text(None)
        # Ticks survive the fresh list replacing the cached one.
        ticked = {row.data.repo.full_name for row in self.rows if row.check.get_active()}
        self.list.remove_all()
        self.rows = [self._row(r) for r in data]
        for row in self.rows:
            if row.data.repo.full_name in ticked:
                row.check.set_active(True)
            self.list.append(row)
        self.stack.set_visible_child_name("list" if data else "empty")
        self.remark()
        return GLib.SOURCE_REMOVE

    def _row(self, data: RepoRow) -> Adw.ActionRow:
        row = Adw.ActionRow(title=data.repo.name, use_markup=False)
        check = Gtk.CheckButton(valign=Gtk.Align.CENTER)
        check.connect("toggled", lambda *_a: self.update_button())
        row.add_prefix(check)
        row.set_activatable_widget(check)
        if data.repo.private:
            row.add_suffix(Gtk.Image(icon_name="changes-prevent-symbolic", tooltip_text=_("Private")))
        go = Gtk.Button(icon_name="go-jump-symbolic", valign=Gtk.Align.CENTER, css_classes=["flat"],
                        tooltip_text=_("Show in the tree"))
        go.connect("clicked", lambda *_a: self._reveal(row))
        row.add_suffix(go)
        row.data, row.check, row.go = data, check, go
        return row

    # ---- state ---------------------------------------------------------

    def remark(self) -> None:
        """Re-read where each repo is placed; the tree may have changed."""
        tree = self.win.ws.tree
        for row in self.rows:
            repo = row.data.repo
            placed = [e.path for e in tree.find_remote(repo.clone_url)]
            row.placed = placed
            where = placed[0] if placed else _("Not placed")
            row.set_subtitle(f"{repo.owner} · {where}")
            row.check.set_sensitive(not placed)
            row.go.set_visible(bool(placed))
            if placed:
                row.check.set_active(False)
                row.add_css_class("placed")
            else:
                row.remove_css_class("placed")
        self._label_toggles()
        self.list.invalidate_filter()
        self.update_button()

    def _filter(self, row) -> bool:
        show = self.show.get_active_name()
        placed = bool(getattr(row, "placed", None))
        if (show == "placed" and not placed) or (show == "unplaced" and placed):
            return False
        q = self.search.get_text().strip().casefold()
        return not q or q in row.data.repo.full_name.casefold()

    def _label_toggles(self) -> None:
        n_placed = sum(1 for row in self.rows if getattr(row, "placed", None))
        n = {"all": len(self.rows), "unplaced": len(self.rows) - n_placed, "placed": n_placed}
        text = {"all": _("All"), "unplaced": _("Not Placed"), "placed": _("Placed")}
        # Counts go in tooltips: in the labels or the title they do not fit
        # the sidebar width.
        for name, toggle in self.toggles.items():
            toggle.set_label(text[name])
            toggle.set_tooltip(str(n[name]) if self.loaded else "")
        if self.loaded:
            self.title.set_subtitle(ngettext("{n} repo", "{n} repos", n["all"]).format(n=n["all"]))

    def selected(self) -> list:
        return [row.data.repo for row in self.rows if row.check.get_active()]

    def update_button(self) -> None:
        n = len(self.selected())
        folder = self.win.place_target()
        try:
            inside = browse.inside_repo(self.win.ws, folder)
        except Exception:
            inside = True
        self.target_label.set_label(_("Into: {folder}").format(folder=self.win.display_path(folder)))
        # Hidden by opacity, not visibility, so the row keeps its height.
        retargeted = folder != self.win.cwd
        self.target_clear.set_opacity(1 if retargeted else 0)
        self.target_clear.set_sensitive(retargeted)
        if n == 0:
            self.place_btn.set_label(_("Select repos to place"))
        else:
            self.place_btn.set_label(ngettext("Place {n} Repo", "Place {n} Repos", n).format(n=n))
        self.place_btn.set_sensitive(n > 0 and not inside)
        self.place_btn.set_tooltip_text(_("Repos cannot be placed inside a repo") if inside else None)

    def _reveal(self, row) -> None:
        if getattr(row, "placed", None):
            self.win.navigate(paths.parent(row.placed[0]))

    # ---- placing -------------------------------------------------------

    def _place(self, *_a) -> None:
        repos = self.selected()
        folder = self.win.place_target()
        ws = self.win.ws

        def work():
            placed, failed = [], []
            for r in repos:
                try:
                    placed.append(ws.place(r.clone_url, folder))
                except OpError as exc:
                    failed.append(f"{r.full_name}: {exc}")
            # Placing never downloads; Get does (D54).
            return placed, failed

        def done(res):
            placed, failed = res
            for row in self.rows:
                row.check.set_active(False)
            if placed:
                self.win.toast(ngettext("{n} repo placed in {folder}", "{n} repos placed in {folder}",
                                        len(placed)).format(n=len(placed), folder=paths.name(folder)
                                                            or self.win.display_path(folder)))
            if failed:
                self.win.alert(_("Some repos were not placed"), "\n".join(failed))
        self.win.run_task(work, done, label=_("Placing repos"))
