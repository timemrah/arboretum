"""Arboretum's GTK application (ARCHITECTURE component 8)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from arboretum import __version__  # noqa: E402
from arboretum.gui import labels, watchdog  # noqa: E402
from arboretum.gui.i18n import _  # noqa: E402

APP_ID = "io.github.timemrah.Arboretum"

CSS = """
.badge { padding: 1px 8px; border-radius: 99px; background: alpha(currentColor, 0.10); }
.badge.warning { background: alpha(@warning_bg_color, 0.25); }
.code { font-size: 2.2em; font-weight: 800; letter-spacing: 0.12em; }
.addressbar { background: alpha(@accent_bg_color, 0.12); border: 1px solid alpha(@accent_color, 0.45);
              border-radius: 12px; padding: 4px; }
.addressbar button { min-height: 30px; padding: 2px 8px; font-weight: normal; }
.addressbar .crumb-sep { color: @accent_color; opacity: 0.7; -gtk-icon-size: 12px; }
.crumb-here { font-weight: 800; margin: 0 8px; color: @accent_color; font-size: 1.1em; }
.fav-chip { border-radius: 99px; padding: 2px 12px; font-weight: normal; }
.fav-chip.current { background: alpha(@yellow_3, 0.30); font-weight: 700; }
.fav-chip.missing { opacity: 0.5; }
row.placed { background-color: alpha(@success_color, 0.13); }
image.folder-mark { -gtk-icon-size: 18px; }
image.repo-mark.clean { color: @success_color; }
image.repo-mark.dirty { color: @warning_color; }
image.repo-mark.ahead { color: @blue_2; }
image.repo-mark.absent { color: @error_color; }
image.repo-mark.problem { color: @error_color; }
.fav-star { color: @yellow_4; }
.signal { padding: 1px 8px; border-radius: 99px; font-weight: 700; }
.signal.neutral { background: alpha(currentColor, 0.10); font-weight: normal; }
.signal.ok { background: alpha(@success_bg_color, 0.20); color: @success_color; font-weight: normal; }
.signal.problem { background: alpha(@error_bg_color, 0.25); color: @error_color; }
.signal.incoming, .signal.outgoing { background: alpha(@blue_3, 0.25); color: @blue_2; }
.signal.changed { background: alpha(@warning_bg_color, 0.30); color: @warning_color; }
banner.changed > revealer > widget { background: alpha(@warning_bg_color, 0.30); color: @warning_color;
                                     font-weight: 700; }
banner.incoming > revealer > widget, banner.outgoing > revealer > widget {
    background: alpha(@blue_3, 0.25); color: @blue_2; font-weight: 700; }
banner button { background: @success_bg_color; color: @success_fg_color; }
dropdown.auto-on > button { background: @success_bg_color; color: @success_fg_color; }
dropdown.auto-on > button:hover { background: mix(@success_bg_color, white, 0.1); }
.setting-item.chosen > label:first-child { font-weight: 700; }
.setting-item.chosen > image { color: @success_color; }
banner button:hover { background: mix(@success_bg_color, white, 0.1); }
.termtabs { padding: 0 6px 6px 6px; }
.termtab { border-radius: 8px; }
.termtab.current { background: alpha(currentColor, 0.12); }
.termtab button { font-weight: normal; }
.termtab-close { min-width: 24px; min-height: 24px; padding: 0; }
row.placed:hover { background-color: alpha(@success_color, 0.19); }
.taskbar { padding: 8px 16px; border-top: 1px solid alpha(currentColor, 0.12);
           background: alpha(currentColor, 0.04); }
"""


class Application(Adw.Application):
    def __init__(self, background: bool = False) -> None:
        flags = Gio.ApplicationFlags.HANDLES_OPEN
        if os.environ.get("ARBORETUM_SNAPSHOT"):
            flags |= Gio.ApplicationFlags.NON_UNIQUE    # tests never meet a running instance
        super().__init__(application_id=APP_ID, flags=flags)
        # Started at login (D51): build the window for the timer and the icon,
        # but show it only when the user asks.
        self.background = background
        self.tray = None

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        # Icons the app ships itself (the repo mark of the terminal panel).
        Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(
            str(Path(__file__).resolve().parent / "icons"))
        for name, fn, accels in (("quit", lambda *a: self.quit(), ["<primary>q"]),
                                 ("about", self._about, [])):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", fn)
            self.add_action(action)
            if accels:
                self.set_accels_for_action(f"app.{name}", accels)
        self._start_tray()
        watchdog.start()

    def _start_tray(self) -> None:
        """The top bar icon (D50). Never in screenshot runs: they must not
        show up in the maintainer's session."""
        if os.environ.get("ARBORETUM_SNAPSHOT"):
            return
        from arboretum.gui import tray
        try:
            self.tray = tray.Tray(APP_ID, "Arboretum", self.show_window, [
                tray.MenuItem(_("Open Arboretum"), self.show_window),
                # All downloaded repos, in the mode picked each time (D54, D65).
                tray.SEPARATOR,
                *(tray.MenuItem(labels.mode_name(m), lambda m=m: self._tray_sync(m))
                  for m in labels.MODES),
                tray.SEPARATOR,
                tray.MenuItem(_("Quit"), self.quit),
            ])
        except GLib.Error as exc:
            print(f"no top bar icon: {exc.message}", file=sys.stderr)
            return
        # The window may be hidden with nothing on screen: keep running.
        self.hold()

    def do_shutdown(self) -> None:
        # Network git runs in its own process group and would outlive the app;
        # stopping lets git clean up a half clone before the app goes (D56).
        for win in self.get_windows():
            stop = getattr(win, "stop_task", None)
            if stop:
                stop()
        Adw.Application.do_shutdown(self)

    def show_window(self) -> None:
        self._window().present()

    def _tray_sync(self, mode) -> None:
        win = self._window()
        win.present()
        if win.ws.cfg.root:
            win.on_sync("", mode)

    def _window(self):
        from arboretum.gui.window import MainWindow
        return self.props.active_window or MainWindow(self)

    def do_activate(self) -> None:
        win = self._window()
        if self.background:
            self.background = False    # the next launch shows the window
            return
        win.present()

    def do_open(self, files, n_files, hint) -> None:
        win = self._window()
        win.present()
        if files and files[0].get_path():
            win.import_file(files[0].get_path())

    def _about(self, *args) -> None:
        about = Adw.AboutDialog(
            application_name="Arboretum", application_icon=APP_ID, version=__version__,
            developer_name=_("Arboretum contributors"),
            comments=_("Carry a folder tree of git repositories between computers. "
                       "Written by Claude (Anthropic) under the maintainer's direction."),
            website="https://github.com/timemrah/arboretum",
            issue_url="https://github.com/timemrah/arboretum/issues",
            license_type=Gtk.License.GPL_3_0)
        about.present(self.props.active_window)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    background = "--background" in argv
    argv = [a for a in argv if a != "--background"]
    return Application(background).run([sys.argv[0] if sys.argv else "arboretum", *argv])
