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
/* Colour has three jobs and no others (D79). The app's actions are green on
   every desktop: with a red system accent, Save looked like Remove From Tree.
   Repo states keep their own colours (D61). Navigation and chrome stay
   neutral. Colours come from libadwaita's variables, so light and dark both
   read. */
:root {
    --accent-bg-color: var(--accent-green);
    --accent-fg-color: white;
    --arb-clean: var(--success-color);
    --arb-changed: var(--warning-color);
    --arb-blue: oklab(from var(--accent-blue) var(--standalone-color-oklab));
    --arb-absent: var(--error-color);
    --arb-star: #e5a50a;
}

/* Badges: one pill shape. Neutral facts (branch, "not downloaded", the sync
   setting) in plain text, states in their colour. */
.signal { padding: 1px 8px; border-radius: 99px; font-weight: 600; }
.signal.neutral { font-weight: normal; background: alpha(currentColor, 0.10); }
.signal.ok { --badge: var(--arb-clean); }
.signal.problem { --badge: var(--arb-absent); }
.signal.incoming, .signal.outgoing { --badge: var(--arb-blue); }
.signal.changed { --badge: var(--arb-changed); }
.signal.ok, .signal.problem, .signal.incoming, .signal.outgoing, .signal.changed {
    color: var(--badge); background: color-mix(in srgb, var(--badge) 16%, transparent); }

/* Repo marks (D61) and stars. */
image.folder-mark { -gtk-icon-size: 18px; }
image.repo-mark.clean { color: var(--arb-clean); }
image.repo-mark.dirty { color: var(--arb-changed); }
image.repo-mark.ahead { color: var(--arb-blue); }
image.repo-mark.absent, image.repo-mark.problem { color: var(--arb-absent); }
.fav-star { color: var(--arb-star); }

/* Address row: a location field, set apart by its shape, not by colour
   (maintainer, D79): the view background in a thin frame, as high as the
   buttons of the folder bar. */
.addressbar { background: var(--view-bg-color); border: 1px solid alpha(currentColor, 0.12);
              border-radius: 9px; padding: 2px; }
.addressbar button { min-height: 28px; padding: 0 8px; font-weight: normal; }
.addressbar button.image-button { min-width: 32px; padding: 0; }
.addressbar .crumb-sep { opacity: 0.45; -gtk-icon-size: 12px; }
.crumb-here { font-weight: 700; margin: 0 8px; }

/* "Where you are" looks the same everywhere: a neutral fill and a heavier
   name (favorite chip, terminal tab). */
.fav-chip { border-radius: 99px; padding: 2px 12px; font-weight: normal;
            box-shadow: inset 0 0 0 1px alpha(currentColor, 0.15); }
.fav-chip.current { font-weight: 700; background: alpha(currentColor, 0.15); box-shadow: none; }
.fav-chip.missing { opacity: 0.5; }
.termtabs { padding: 0 6px 6px 6px; }
.termtab { border-radius: 8px; }
.termtab button { font-weight: normal; }
.termtab.current { background: alpha(currentColor, 0.15); }
.termtab.current button { font-weight: 700; }
.termtab-close { min-width: 24px; min-height: 24px; padding: 0; }

/* Automatic sync on: the button in the action colour (D75). */
dropdown.auto-on > button { background: var(--accent-bg-color); color: var(--accent-fg-color); }
dropdown.auto-on > button:hover { background-image: image(alpha(currentColor, 0.1)); }
.setting-item.chosen > label:first-child { font-weight: 700; }
.setting-item.chosen > image { color: var(--accent-color); }

/* Inside a repo: the banner in the colour of what waits (D69), inset and
   rounded like the list under it. */
banner > revealer > widget { margin: 6px 12px 0 12px; border-radius: 12px; }
banner.changed { --banner-color: var(--warning-bg-color); }
banner.incoming, banner.outgoing { --banner-color: var(--accent-blue); }
banner.changed > revealer > widget > label { color: var(--arb-changed); font-weight: 700; }
banner.incoming > revealer > widget > label, banner.outgoing > revealer > widget > label {
    color: var(--arb-blue); font-weight: 700; }

/* The header's overview: a list that reads like a menu. */
.overview-pop button { font-weight: normal; padding-left: 8px; padding-right: 8px; }

row.placed { background-color: alpha(@success_color, 0.13); }
row.placed:hover { background-color: alpha(@success_color, 0.19); }
.code { font-size: 2.2em; font-weight: 800; letter-spacing: 0.12em; }
.taskbar { padding: 8px 12px; border-top: 1px solid alpha(currentColor, 0.12);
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
