"""Dialogs: names, sync settings, first-run folder choice, GitHub login."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from gi.repository import Adw, Gdk, GLib, GObject, Gtk

from arboretum import github, levels, paths
from arboretum.gui.i18n import _
from arboretum.gui.labels import level_help, level_name, trigger_name
from arboretum.levels import AUTO, MANUAL, Level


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
    """The two sync setting lists for one tree path. Item 0 of each is
    "inherit" (or "default" at the root); the rest are the explicit values."""
    levels: list[str]
    triggers: list[str]
    level: int
    trigger: int
    base_level: Level
    base_trigger: str


def level_choices(ws, path: str) -> LevelChoices:
    current = ws.cfg.levels.get(path, {})
    if path:
        base = ws.effective(paths.parent(path))
        base_level, base_trigger = base.level, base.trigger
        inherit = _("Inherit: {value}")
    else:
        base_level, base_trigger = levels.DEFAULT_LEVEL, levels.DEFAULT_TRIGGER
        inherit = _("Default: {value}")
    return LevelChoices(
        [inherit.format(value=level_name(base_level))] + [level_name(lv) for lv in Level],
        [inherit.format(value=trigger_name(base_trigger)), trigger_name(AUTO), trigger_name(MANUAL)],
        1 + list(Level).index(Level.parse(current["level"], legacy=True)) if "level" in current else 0,
        1 + (AUTO, MANUAL).index(current["trigger"]) if current.get("trigger") in (AUTO, MANUAL) else 0,
        base_level, base_trigger)


def chosen_setting(level: int, trigger: int) -> tuple[str | None, str | None]:
    """List positions back to Workspace.set_level arguments; None = inherit."""
    return (None if level == 0 else list(Level)[level - 1].label,
            None if trigger == 0 else (AUTO, MANUAL)[trigger - 1])


def when_help(ws, trigger: str) -> str:
    return (_("Runs when Arboretum starts and every {n} minutes while it is open.")
            .format(n=ws.cfg.sync_interval_minutes) if trigger == AUTO
            else _("Runs only when you choose Sync Now."))


def level_dialog(parent: Gtk.Widget, ws, path: str,
                 on_save: Callable[[str | None, str | None], None]) -> None:
    ch = level_choices(ws, path)
    base_level, base_trigger = ch.base_level, ch.base_trigger
    level_row = Adw.ComboRow(title=_("Sync level"), use_subtitle=True,
                             model=Gtk.StringList.new(ch.levels), selected=ch.level)
    trigger_row = Adw.ComboRow(title=_("When"), use_subtitle=True,
                               model=Gtk.StringList.new(ch.triggers), selected=ch.trigger)
    rows = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
    rows.append(level_row)
    rows.append(trigger_row)
    help_label = Gtk.Label(wrap=True, xalign=0, css_classes=["dim-label"], max_width_chars=48)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    box.append(rows)
    box.append(help_label)

    def chosen() -> tuple[str | None, str | None]:
        return chosen_setting(level_row.get_selected(), trigger_row.get_selected())

    def update(*_a):
        lv, tr = chosen()
        level = Level.parse(lv) if lv else base_level
        trigger = tr or base_trigger
        when = when_help(ws, trigger)
        help_label.set_label(level_help(level) + ("\n\n" + when if level > Level.FREE else ""))
        # "When" means nothing for Free: nothing runs by itself (D44).
        trigger_row.set_sensitive(level > Level.FREE)
    level_row.connect("notify::selected", update)
    trigger_row.connect("notify::selected", update)
    update()

    name = paths.name(path) if path else Path(ws.root).name
    d = Adw.AlertDialog(heading=_("Sync settings for “{name}”").format(name=name),
                        body=_("Applies to this item and to everything inside it that has no "
                               "setting of its own. Only this computer is affected."))
    d.set_extra_child(box)
    d.set_prefer_wide_layout(True)
    d.add_response("cancel", _("Cancel"))
    d.add_response("save", _("Save"))
    d.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
    d.set_default_response("save")
    d.set_close_response("cancel")
    d.connect("response", lambda _d, r: r == "save" and on_save(*chosen()))
    d.present(parent)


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
