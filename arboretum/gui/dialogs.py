"""Dialogs: names, sync settings, first-run folder choice, GitHub login."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from gi.repository import Adw, Gdk, GLib, GObject, Gtk

from arboretum import config, github, levels, paths
from arboretum.gui.i18n import _
from arboretum.gui.labels import level_help, level_name
from arboretum.levels import Level


def valid_name(name: str) -> bool:
    return bool(name) and "/" not in name and "\0" not in name and not name.startswith(".")


def ask_name(parent: Gtk.Widget, heading: str, initial: str, accept: str,
             on_ok: Callable[[str], None]) -> None:
    entry = Gtk.Entry(text=initial, activates_default=True)
    d = Adw.AlertDialog(heading=heading)
    d.add_response("cancel", _("Cancel"))
    d.add_response("ok", accept)
    d.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
    d.set_default_response("ok")
    d.set_close_response("cancel")
    d.set_extra_child(entry)

    def check(*_a):
        name = entry.get_text().strip()
        d.set_response_enabled("ok", valid_name(name) and name != initial)
    entry.connect("changed", check)
    check()
    d.connect("response", lambda _d, r: r == "ok" and on_ok(entry.get_text().strip()))
    d.present(parent)
    entry.grab_focus()


def confirm(parent: Gtk.Widget, heading: str, body: str, responses: list[tuple[str, str, str]],
            on_response: Callable[[str], None], on_cancel: Callable[[], None] | None = None) -> None:
    """responses: (id, label, "suggested" | "destructive" | "")."""
    d = Adw.AlertDialog(heading=heading, body=body)
    d.add_response("cancel", _("Cancel"))
    d.set_close_response("cancel")
    for rid, label, look in responses:
        d.add_response(rid, label)
        if look == "suggested":
            d.set_response_appearance(rid, Adw.ResponseAppearance.SUGGESTED)
            d.set_default_response(rid)
        elif look == "destructive":
            d.set_response_appearance(rid, Adw.ResponseAppearance.DESTRUCTIVE)
    d.connect("response", lambda _d, r: on_response(r) if r != "cancel" else on_cancel and on_cancel())
    d.present(parent)


def message(parent: Gtk.Widget, heading: str, body: str) -> None:
    d = Adw.AlertDialog(heading=heading, body=body)
    d.add_response("ok", _("OK"))
    d.present(parent)


@dataclass
class LevelChoices:
    """The automatic sync choices for one tree path (D54, D58). Below the
    root the first item is Default: follow the parent folder. The root has
    no parent to follow, so it lists the three levels only."""
    levels: list[str]
    level: int                  # position of the current setting
    base_level: Level           # what Default means here (the parent's level)
    inherit: bool               # the list starts with Default

    @property
    def hint(self) -> str:
        """Shown beside Default in the open list."""
        return _("parent folder: {value}").format(value=level_name(self.base_level))


def level_choices(ws, path: str) -> LevelChoices:
    current = ws.cfg.levels.get(path, {})
    stored = Level.parse(current["level"], legacy=True) if "level" in current else None
    names = [level_name(lv) for lv in Level]
    if not path:
        level = stored if stored is not None else levels.DEFAULT_LEVEL
        return LevelChoices(names, list(Level).index(level), levels.DEFAULT_LEVEL, False)
    base = ws.effective(paths.parent(path)).level
    return LevelChoices([_("Default")] + names,
                        0 if stored is None else 1 + list(Level).index(stored), base, True)


def chosen_setting(ch: LevelChoices, position: int) -> str | None:
    """A list position back to a Workspace.set_level argument; None = no
    setting of its own (Default; at the root, Off, which is the default)."""
    if ch.inherit:
        return None if position == 0 else list(Level)[position - 1].label
    level = list(Level)[position]
    return None if level == levels.DEFAULT_LEVEL else level.label


def when_help(ws) -> str:
    return (_("Runs when Arboretum starts and every {n} minutes while it runs, also with the "
              "window closed.").format(n=ws.cfg.sync_interval_minutes))


def level_dialog(parent: Gtk.Widget, ws, path: str,
                 on_save: Callable[[str | None], None]) -> None:
    ch = level_choices(ws, path)
    shown = list(ch.levels)
    if ch.inherit:
        shown[0] = f"{shown[0]} ({ch.hint})"
    level_row = Adw.ComboRow(title=_("Automatic sync"), use_subtitle=True,
                             model=Gtk.StringList.new(shown), selected=ch.level)
    rows = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
    rows.append(level_row)
    help_label = Gtk.Label(wrap=True, xalign=0, css_classes=["dim-label"], max_width_chars=48)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    box.append(rows)
    box.append(help_label)

    def update(*_a):
        lv = chosen_setting(ch, level_row.get_selected())
        level = Level.parse(lv) if lv else ch.base_level
        help_label.set_label(level_help(level) + ("\n\n" + when_help(ws) if level > Level.FREE else ""))
    level_row.connect("notify::selected", update)
    update()

    name = paths.name(path) if path else Path(ws.root).name
    d = Adw.AlertDialog(heading=_("Automatic sync for “{name}”").format(name=name),
                        body=_("Applies to this item and to everything inside it that has no "
                               "setting of its own. Only this computer is affected."))
    d.set_extra_child(box)
    d.set_prefer_wide_layout(True)
    d.add_response("cancel", _("Cancel"))
    d.add_response("save", _("Save"))
    d.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
    d.set_default_response("save")
    d.set_close_response("cancel")
    d.connect("response", lambda _d, r: r == "save" and on_save(chosen_setting(ch, level_row.get_selected())))
    d.present(parent)


def schedule_dialog(parent: Gtk.Widget, ws, on_save: Callable[[int, int], None]) -> None:
    """Main menu → Schedule (D63): how often the remotes are looked at and
    how often automatic sync runs, in minutes."""
    def spin(title: str, subtitle: str, value: int) -> Adw.SpinRow:
        row = Adw.SpinRow.new_with_range(config.INTERVAL_MIN, config.INTERVAL_MAX, 1)
        row.set_title(title)
        row.set_subtitle(subtitle)
        row.set_value(value)
        return row
    check = spin(_("Remote check"), _("minutes"), ws.cfg.check_interval_minutes)
    sync = spin(_("Automatic sync"), _("minutes"), ws.cfg.sync_interval_minutes)
    rows = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
    rows.append(check)
    rows.append(sync)
    d = Adw.AlertDialog(heading=_("Schedule"),
                        body=_("Remote check looks at every downloaded repo and changes nothing. "
                               "Automatic sync runs for folders whose sync is On or On (commit). "
                               "Both run when Arboretum starts and then every so many minutes, "
                               "also with the window closed."))
    d.set_extra_child(rows)
    d.set_prefer_wide_layout(True)
    d.add_response("cancel", _("Cancel"))
    d.add_response("save", _("Save"))
    d.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
    d.set_default_response("save")
    d.set_close_response("cancel")
    d.connect("response", lambda _d, r: r == "save" and on_save(int(check.get_value()),
                                                                 int(sync.get_value())))
    d.present(parent)


def commit_message(parent: Gtk.Widget, heading: str, initial: str,
                   on_ok: Callable[[str], None]) -> None:
    """Commit and Sync (D54): the message the commits get, one for every repo."""
    entry = Adw.EntryRow(title=_("Commit message"), text=initial, activates_default=True)
    fields = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
    fields.append(entry)
    d = Adw.AlertDialog(heading=heading)
    d.add_response("cancel", _("Cancel"))
    d.add_response("ok", _("Commit and Sync"))
    d.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
    d.set_default_response("ok")
    d.set_close_response("cancel")
    d.set_extra_child(fields)
    d.set_prefer_wide_layout(True)
    entry.connect("changed", lambda *_a: d.set_response_enabled("ok", bool(entry.get_text().strip())))
    d.connect("response", lambda _d, r: r == "ok" and on_ok(entry.get_text().strip()))
    d.present(parent)
    entry.grab_focus()


def choose_included(parent: Gtk.Widget, root: Path, on_done: Callable[[list[str]], None],
                    off: set[str] = frozenset()) -> None:
    """First run: which top-level folders the app may read. Only names are
    listed; nothing inside them is opened. *off*: names that start switched
    off (folders already excluded on this machine)."""
    try:
        with os.scandir(root) as it:
            names = sorted((e.name for e in it if e.is_dir(follow_symlinks=False)
                            and not e.name.startswith(".")), key=str.casefold)
    except OSError:
        names = []
    if not names:
        on_done([])
        return
    rows = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
    switches = []
    for n in names:
        row = Adw.SwitchRow(title=n, active=n not in off, use_markup=False)
        rows.append(row)
        switches.append((n, row))
    scroll = Gtk.ScrolledWindow(child=rows, propagate_natural_height=True, max_content_height=340,
                                hscrollbar_policy=Gtk.PolicyType.NEVER)
    d = Adw.AlertDialog(heading=_("Which folders belong to the tree?"),
                        body=_("Arboretum reads the folders switched on and adds the repos in them "
                               "to the tree. It never reads a folder you switch off."))
    d.set_extra_child(scroll)
    d.add_response("cancel", _("Cancel"))
    d.add_response("go", _("Continue"))
    d.set_response_appearance("go", Adw.ResponseAppearance.SUGGESTED)
    d.set_default_response("go")
    d.set_close_response("cancel")
    d.connect("response", lambda _d, r: r == "go" and on_done(
        [n for n, row in switches if not row.get_active()]))
    d.present(parent)


class LoginDialog(Adw.Dialog):
    """GitHub device flow (D32): show the code, open the browser, wait."""

    def __init__(self, ws, on_success: Callable[[github.User], None]):
        super().__init__(title=_("Log In to GitHub"), content_width=460)
        self.ws = ws
        self.on_success = on_success
        self.cancelled = False
        self.uri = "https://github.com/login/device"
        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_top=12,
                      margin_bottom=30, margin_start=30, margin_end=30)
        self.info = Gtk.Label(label=_("Asking GitHub for a code…"), wrap=True,
                              justify=Gtk.Justification.CENTER)
        self.code = Gtk.Label(css_classes=["code"], selectable=True, visible=False)
        self.open_btn = Gtk.Button(label=_("Copy Code and Open GitHub"), halign=Gtk.Align.CENTER,
                                   css_classes=["pill", "suggested-action"], visible=False)
        self.open_btn.connect("clicked", self._open)
        self.wait = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, visible=False)
        self.wait.append(Adw.Spinner())
        self.wait.append(Gtk.Label(label=_("Waiting for your approval on GitHub…"),
                                   css_classes=["dim-label"]))
        for w in (self.info, self.code, self.open_btn, self.wait):
            box.append(w)
        view.set_content(box)
        self.set_child(view)
        self.connect("closed", self._closed)
        threading.Thread(target=self._work, daemon=True).start()

    def _closed(self, *_a) -> None:
        self.cancelled = True

    def _work(self) -> None:
        try:
            code = github.start_device_flow()
            GLib.idle_add(self._show_code, code)
            token = github.poll_device_flow(code, cancelled=lambda: self.cancelled)
            user = self.ws.login_with_token(token)
        except Exception as exc:          # shown to the user, never raised in a thread
            if not self.cancelled:
                GLib.idle_add(self._fail, str(exc))
            return
        GLib.idle_add(self._done, user)

    def _show_code(self, code: github.DeviceCode) -> bool:
        self.uri = code.verification_uri
        self.info.set_label(_("Enter this code on the GitHub page:"))
        self.code.set_label(code.user_code)
        for w in (self.code, self.open_btn, self.wait):
            w.set_visible(True)
        return GLib.SOURCE_REMOVE

    def _open(self, *_a) -> None:
        value = GObject.Value(GObject.TYPE_STRING, self.code.get_label())
        self.get_clipboard().set_content(Gdk.ContentProvider.new_for_value(value))
        Gtk.UriLauncher.new(self.uri).launch(self.get_root(), None, None, None)

    def _done(self, user: github.User) -> bool:
        self.close()
        self.on_success(user)
        return GLib.SOURCE_REMOVE

    def _fail(self, reason: str) -> bool:
        self.info.set_label(_("Login failed: {reason}").format(reason=reason))
        for w in (self.code, self.open_btn, self.wait):
            w.set_visible(False)
        return GLib.SOURCE_REMOVE
