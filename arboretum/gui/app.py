"""Arboretum's GTK application (ARCHITECTURE component 8)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from arboretum import __version__, system  # noqa: E402
from arboretum.gui import labels, watchdog  # noqa: E402
from arboretum.gui.i18n import _  # noqa: E402

APP_ID = "io.github.timemrah.Arboretum"

# Only while the style is dark: GTK 4.18's CSS has no prefers-color-scheme,
# so this provider is added and removed as libadwaita's dark flag changes.
CSS_DARK = """
list.boxed-list.fav-list { background-color: color-mix(in srgb, #2a3f6e 35%, var(--card-bg-color)); }
"""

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
/* The favorites section's list tinted towards navy, so it reads apart from
   the folder's own lists (maintainer, D83). Mixed into the card colour, so
   light and dark both keep their contrast; deeper after the first try read
   as too light. */
list.boxed-list.fav-list { background-color: color-mix(in srgb, var(--blue-5) 32%, var(--card-bg-color)); }

/* Address row: a location field, set apart by its shape, not by colour
   (maintainer, D79): the view background, no frame (the background alone
   sets it apart, maintainer, D84). Taller than the
   folder bar's buttons: at their height it read as too thin (maintainer,
   2026-12-10). */
.addressbar { background: var(--view-bg-color);
              border-radius: 10px; padding: 3px; font-size: 1.05em; }
.addressbar button { min-height: 36px; padding: 0 10px; font-weight: normal; }
.addressbar button.image-button { min-width: 38px; padding: 0; }
.addressbar .crumb-sep { opacity: 0.45; -gtk-icon-size: 12px; }
/* The open folder: plain text in the buttons' padding and weight, so a
   name keeps its place when it turns into a button on going deeper
   (maintainer, D84: bold made it shift). */
.crumb-here { margin: 0 10px; }

/* "Where you are" looks the same everywhere: a neutral fill and a heavier
   name (favorite row, terminal tab). */
row.current { background: alpha(currentColor, 0.08); }
row.current .row-name { font-weight: 700; }
row.missing { opacity: 0.5; }
.termtabs { padding: 0 6px 6px 6px; }
.termtab { border-radius: 8px; }
.termtab button { font-weight: normal; }
.termtab.current { background: alpha(currentColor, 0.15); }
.termtab.current button { font-weight: 700; }
.termtab-close { min-width: 24px; min-height: 24px; padding: 0; }
/* A project's tabs together in one outline (D109); a dragged tab shows
   where it lands by an accent edge. */
.termgroup { border: 1px solid alpha(currentColor, 0.15); border-radius: 10px; padding: 1px; }
.termgroup.current { border-color: alpha(currentColor, 0.35); }
.termgroup-head { font-weight: normal; padding-left: 6px; padding-right: 6px; }
.termgroup.current > .termgroup-head { font-weight: 700; }
/* From an agent to the one it opened (D119); it breathes while that works. */
.agent-link { opacity: 0.55; -gtk-icon-size: 16px; }
.agent-link.running { color: var(--accent-color);
                      animation: agent-works 1.6s ease-in-out infinite alternate; }
@keyframes agent-works { from { opacity: 1; } to { opacity: 0.35; } }
.drop-before { box-shadow: inset 3px 0 var(--accent-color); }
/* Open Together (D111): each offer row joined to it by a line; a lit line
   is linked. */
.link { padding: 0; min-width: 36px; background: none; box-shadow: none; border-radius: 0; }
.link .link-line { min-height: 3px; background: alpha(currentColor, 0.15); }
.link:hover .link-line { background: alpha(currentColor, 0.35); }
.link:checked .link-line { background: var(--accent-color); min-height: 4px; }
.together { border-radius: 18px; padding: 12px 14px; }
.drop-after { box-shadow: inset -3px 0 var(--accent-color); }

/* Automatic sync on: the button in the action colour (D75). */
dropdown.auto-on > button { background: var(--accent-bg-color); color: var(--accent-fg-color); }
dropdown.auto-on > button:hover { background-image: image(alpha(currentColor, 0.1)); }
.setting-item.chosen > label:first-child { font-weight: 700; }
.setting-item.chosen > image { color: var(--accent-color); }

/* The action and its explanation share one outline in the folder bar. */
.repo-action {
    --state: var(--arb-blue);
    background: color-mix(in srgb, var(--state) 13%, transparent);
    border-radius: 9px;
}
.repo-action.changed { --state: var(--arb-changed); }
.repo-action > button { border-radius: 9px 0 0 9px; }
.repo-action > label { color: var(--state); font-weight: 600; padding: 0 10px; }

/* Keep each repo and its badges together, distinct from the global actions. */
.overview-pop button { font-weight: normal; padding-left: 8px; padding-right: 8px; }

.overview-pop button.overview-repo {
    padding: 9px 10px;
    border-radius: 11px;
    background-color: alpha(currentColor, 0.055);
}
.overview-pop button.overview-repo:hover { background-color: alpha(currentColor, 0.10); }
.overview-pop button.overview-repo:active { background-color: alpha(currentColor, 0.15); }

row.placed { background-color: alpha(@success_color, 0.13); }
row.placed:hover { background-color: alpha(@success_color, 0.19); }
.code { font-size: 2.2em; font-weight: 800; letter-spacing: 0.12em; }
/* Plan limits of the coding agents (D113): cards like the list's, a bar
   that fills as the plan is used, in the repo states' colours. */
.quota-panel { padding: 9px 12px 12px 12px; }
/* Folded to one line (D114). */
.quota-panel.folded { padding-top: 3px; padding-bottom: 6px; }
.quota-line { min-height: 28px; }
/* Numbers alone: each agent's icon and values on a ground of their own, so
   the eye takes them as one group. Not around the bars (D118). */
.quota-brief { background: var(--card-bg-color); color: var(--card-fg-color);
               border-radius: 9px; padding: 0 5px;
               box-shadow: 0 0 0 1px alpha(currentColor, 0.1); }
.quota-fold { min-width: 28px; min-height: 28px; padding: 0; margin: 3px 6px 0 0; }
.folded .quota-fold { margin: 0; }
.quota-card { background: var(--card-bg-color); color: var(--card-fg-color);
              border-radius: 12px; padding: 10px 12px;
              box-shadow: 0 0 0 1px alpha(currentColor, 0.08); }
.stale .quota-meter { opacity: 0.5; }
.quota-meter { --meter: var(--arb-clean); }
.quota-meter.low { --meter: var(--arb-changed); }
.quota-meter.out { --meter: var(--arb-absent); }
.quota-meter progressbar > trough { min-height: 8px; min-width: 24px; border-radius: 99px;
                                    background: alpha(currentColor, 0.12); }
.quota-meter progressbar > trough > progress { min-height: 8px; min-width: 0; border-radius: 99px;
                                               background: var(--meter); }
/* On the folded line the number stands inside its bar (D117): the fill is
   thinned so the text reads the same over it and over the empty part. */
.quota-bar progressbar > trough { min-height: 18px; min-width: 40px; border-radius: 6px; }
.quota-bar progressbar > trough > progress { min-height: 18px; border-radius: 6px;
    background: color-mix(in srgb, var(--meter) 50%, transparent); }
.quota-bar label { font-weight: 700; padding: 0 4px; }
.quota-used { font-weight: 700; }
.quota-meter.low .quota-used, .quota-meter.out .quota-used,
.quota-used.low, .quota-used.out { color: var(--meter); }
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

    def _apply_dark_css(self) -> None:
        display = Gdk.Display.get_default()
        if Adw.StyleManager.get_default().get_dark():
            # One above the app's own CSS, so the dark rule wins.
            Gtk.StyleContext.add_provider_for_display(
                display, self._dark_css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        else:
            Gtk.StyleContext.remove_provider_for_display(display, self._dark_css)

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._dark_css = Gtk.CssProvider()
        self._dark_css.load_from_string(CSS_DARK)
        style = Adw.StyleManager.get_default()
        style.connect("notify::dark", lambda *_a: self._apply_dark_css())
        self._apply_dark_css()
        # Icons the app ships itself (the repo mark of the terminal panel).
        Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(
            str(Path(__file__).resolve().parent / "icons"))
        for name, fn, accels in (("quit", lambda *a: self.request_quit(), ["<primary>q"]),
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
        # StatusNotifierItem is a Linux desktop protocol; Windows and macOS
        # have no session bus to offer it on (D87): there closing quits.
        if not sys.platform.startswith("linux"):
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
                tray.MenuItem(_("Quit"), self.request_quit),
            ])
        except GLib.Error as exc:
            print(f"no top bar icon: {exc.message}", file=sys.stderr)
            return
        # The window may be hidden with nothing on screen: keep running.
        self.hold()

    def request_quit(self) -> None:
        for win in self.get_windows():
            panel = getattr(win, "term", None)
            if panel is not None and panel.confirm_quit(self.quit):
                return
        self.quit()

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
            if self.tray is not None:
                return
            # No tray icon (Windows): a hidden window could never be reached
            # again, so start at login shows it minimized instead.
            win.present()
            win.minimize()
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
    if not system.single_instance(APP_ID, "Arboretum"):
        return 0
    background = "--background" in argv
    argv = [a for a in argv if a != "--background"]
    return Application(background).run([sys.argv[0] if sys.argv else "arboretum", *argv])
