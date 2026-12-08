"""The terminal side panel (D49): one shell per repo, started in the repo's
folder the first time the panel shows that repo and kept running while the
user looks at other repos, so coming back finds the shell as it was left.

VTE is optional at import time: without it the window hides the Terminal
button and everything else works (and macOS/Windows builds have no VTE)."""

from __future__ import annotations

import os
import pwd
from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from arboretum import browse, disk
from arboretum.gui import labels
from arboretum.gui.i18n import _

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
            shell = pwd.getpwuid(os.getuid()).pw_shell
        except KeyError:
            shell = ""
    return shell if shell and os.access(shell, os.X_OK) else "/bin/sh"


class TerminalPanel:
    """Owns an Adw.ToolbarView (a final type, so not subclassed): `view`.
    The window says which repo to show (`follow`) and whether the panel is on
    screen (`set_shown`); shells start only while it is on screen."""

    def __init__(self, win):
        self.win = win
        self.view = Adw.ToolbarView()
        self.terms: dict[str, Vte.Terminal] = {}
        self.target: str | None = None      # repo the panel should show
        self.current: str | None = None     # repo the panel shows
        self.shown = False

        header = Adw.HeaderBar()
        self.title = Adw.WindowTitle(title=_("Terminal"))
        header.set_title_widget(self.title)
        # What the shell sits in, at a glance (D53): a git repo in green, a
        # repo not downloaded yet in yellow, a plain folder in red.
        self.kind = Gtk.Image(visible=False, margin_start=6)
        header.pack_start(self.kind)
        # "Remote +N" as on the repo's row (D61).
        self.remote = Gtk.Label(visible=False, valign=Gtk.Align.CENTER,
                                css_classes=["caption", "signal", "incoming"])
        header.pack_start(self.remote)
        self.view.add_top_bar(header)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE, vexpand=True)
        self.stack.add_named(Adw.StatusPage(
            icon_name="utilities-terminal-symbolic", title=_("No folder selected"),
            description=_("Click a folder in the list, or open one, to get a terminal in it. "
                          "Each folder keeps its own terminal."),
            css_classes=["compact"]), "none")
        again = Gtk.Button(label=_("Open Again"), halign=Gtk.Align.CENTER, css_classes=["pill"])
        again.connect("clicked", lambda *_a: self._show(self.current, focus=True))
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
        self.menu = Gio.Menu()
        self.menu.append(_("Copy"), "term.copy")
        self.menu.append(_("Paste"), "term.paste")

        style = Adw.StyleManager.get_default()
        style.connect("notify::dark", lambda *_a: [self._colour(t) for t in self.terms.values()])

    # ---- what the window calls -------------------------------------------

    def follow(self, path: str | None) -> None:
        """The repo the user is looking at; None keeps the one shown."""
        if path is None or path == self.target:
            return
        self.target = path
        if self.shown:
            self._show(path)

    def set_shown(self, shown: bool, focus: bool = False) -> None:
        self.shown = shown
        if shown:
            self._show(self.target, focus=focus)

    def prune(self) -> None:
        """Close the shells of repos whose folder is gone (removed from the
        computer, renamed, moved): a shell left in a trashed folder would let
        the user work in the trash without noticing."""
        root = self.win.ws.root if self.win.ws.cfg.root else None
        for path in list(self.terms):
            if root is None or not (root / path).is_dir():
                self._close(path)
        if self.target is not None and (root is None or not (root / self.target).is_dir()):
            self.target = None
            if self.shown:
                self._show(None)

    # ---- inside --------------------------------------------------------

    def _show(self, path: str | None, focus: bool = False) -> None:
        self.current = path
        if path is None:
            self.title.set_title(_("Terminal"))
            self.title.set_subtitle("")
            self.kind.set_visible(False)
            self.remote.set_visible(False)
            self.stack.set_visible_child_name("none")
            return
        self.title.set_title(Path(path).name if path else Path(self.win.ws.cfg.root).name)
        self.title.set_subtitle(self.win.display_path(path))
        self._mark(path)
        term = self.terms.get(path)
        if term is None:
            term = self._start(path)
            if term is None:
                return
        self.stack.set_visible_child_name(self._page(path))
        if focus:
            term.grab_focus()

    def refresh_mark(self) -> None:
        """The window read new git statuses: recolour the mark."""
        if self.current is not None:
            self._mark(self.current)

    def _mark(self, path: str) -> None:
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
        self.kind.set_from_icon_name(icon)
        self.kind.set_css_classes(classes)
        self.kind.set_tooltip_text(tip)
        self.kind.set_visible(True)
        behind = st.behind if st is not None else 0
        self.remote.set_label(_("Remote +{n}").format(n=behind))
        self.remote.set_visible(behind > 0)

    @staticmethod
    def _page(path: str) -> str:
        return "t:" + path

    def _start(self, path: str):
        try:
            cwd = disk.safe_path(self.win.ws.root, path)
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
        term.connect("child-exited", self._exited, path)
        box = Gtk.ScrolledWindow(child=term, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.stack.add_named(box, self._page(path))
        self.terms[path] = term
        # The app's own environment, as any terminal: the git token the app
        # uses (D40) lives only in the env of git processes it starts itself.
        term.spawn_async(Vte.PtyFlags.DEFAULT, str(cwd), [user_shell()], None,
                         GLib.SpawnFlags.DEFAULT, None, None, -1, None, self._spawned, path)
        return term

    def _spawned(self, _term, _pid, error, path) -> None:
        if error is not None:
            self._close(path)
            if self.current == path:
                self.ended.set_title(_("The terminal could not start"))
                self.ended.set_description(str(error))
                self.stack.set_visible_child_name("ended")

    def _exited(self, _term, _status, path) -> None:
        self._close(path)
        if self.current == path:
            self.ended.set_title(_("Terminal closed"))
            self.ended.set_description(self.win.display_path(path))
            self.stack.set_visible_child_name("ended")

    def _close(self, path: str) -> None:
        term = self.terms.pop(path, None)
        if term is None:
            return
        page = self.stack.get_child_by_name(self._page(path))
        if page is not None:
            self.stack.remove(page)

    def _visible(self):
        return self.terms.get(self.current) if self.current is not None else None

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
