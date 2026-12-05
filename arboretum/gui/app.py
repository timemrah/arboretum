"""Arboretum's GTK application (ARCHITECTURE component 8)."""

from __future__ import annotations

import os
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, Gtk  # noqa: E402

from arboretum import __version__  # noqa: E402
from arboretum.gui.i18n import _  # noqa: E402

APP_ID = "io.github.timemrah.Arboretum"

CSS = """
.badge { padding: 1px 8px; border-radius: 99px; background: alpha(currentColor, 0.10); }
.badge.warning { background: alpha(@warning_bg_color, 0.25); }
.code { font-size: 2.2em; font-weight: 800; letter-spacing: 0.12em; }
.addressbar { background: alpha(currentColor, 0.07); border-radius: 10px; padding: 3px; }
.addressbar button { min-height: 30px; padding: 2px 8px; font-weight: normal; }
.crumb-sep { opacity: 0.45; -gtk-icon-size: 12px; }
.crumb-here { font-weight: 700; margin: 0 8px; }
row.placed { background-color: alpha(@success_color, 0.13); }
row.placed:hover { background-color: alpha(@success_color, 0.19); }
.taskbar { padding: 8px 16px; border-top: 1px solid alpha(currentColor, 0.12);
           background: alpha(currentColor, 0.04); }
"""


class Application(Adw.Application):
    def __init__(self) -> None:
        flags = Gio.ApplicationFlags.HANDLES_OPEN
        if os.environ.get("ARBORETUM_SNAPSHOT"):
            flags |= Gio.ApplicationFlags.NON_UNIQUE    # tests never meet a running instance
        super().__init__(application_id=APP_ID, flags=flags)

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        for name, fn, accels in (("quit", lambda *a: self.quit(), ["<primary>q"]),
                                 ("about", self._about, [])):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", fn)
            self.add_action(action)
            if accels:
                self.set_accels_for_action(f"app.{name}", accels)

    def _window(self):
        from arboretum.gui.window import MainWindow
        return self.props.active_window or MainWindow(self)

    def do_activate(self) -> None:
        self._window().present()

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
    return Application().run([sys.argv[0] if sys.argv else "arboretum", *argv])
