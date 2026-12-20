"""One text buffer and its tab in the terminal panel."""

from pathlib import Path

import gi
from gi.repository import Adw, Gio, Gtk, Pango

from arboretum.gui import dialogs
from arboretum.gui.i18n import _
from arboretum.gui.preview import MarkdownPage
from arboretum.textfile import Document, FileChanged
from arboretum.workspace import OpError

try:
    gi.require_version("GtkSource", "5")
    from gi.repository import GtkSource
except (ImportError, ValueError):
    # The Windows build and older local launchers may lack the typelib.
    GtkSource = None


def source_language(doc: Document):
    if GtkSource is None:
        return None
    name = Path(doc.path).name
    # Content also identifies extensionless scripts by their shebang.
    mime, _uncertain = Gio.content_type_guess(name, doc.original[:4096])
    return GtkSource.LanguageManager.get_default().guess_language(name, mime)


def apply_scheme(buffer, dark: bool):
    if GtkSource is not None and isinstance(buffer, GtkSource.Buffer):
        name = "Adwaita-dark" if dark else "Adwaita"
        buffer.set_style_scheme(GtkSource.StyleSchemeManager.get_default().get_scheme(name))


class FileTab:
    def __init__(self, panel, path: str, icon: str):
        self.panel = panel
        self.win = panel.win
        self.root = self.win.ws.root
        self.path = path
        self.icon = icon
        self.tab = Gtk.Box(css_classes=["termtab"])
        content = Gtk.Box(spacing=6)
        content.append(Gtk.Image(icon_name=icon))
        name = Path(path).name
        # Cut only past 12 letters, as terminal tabs (D109).
        content.append(Gtk.Label(label=name) if len(name) <= 12 else
                       Gtk.Label(label=name, ellipsize=Pango.EllipsizeMode.MIDDLE, width_chars=12,
                                 max_width_chars=22))
        self.dot = Gtk.Label(label="●", visible=False, tooltip_text=_("Unsaved changes"))
        content.append(self.dot)
        select = Gtk.Button(child=content, css_classes=["flat"], tooltip_text=self.win.display_path(path))
        select.connect("clicked", lambda *_a: panel.show_file(self))
        close = Gtk.Button(icon_name="window-close-symbolic", valign=Gtk.Align.CENTER,
                           css_classes=["flat", "circular", "termtab-close"], tooltip_text=_("Close File"))
        close.connect("clicked", lambda *_a: self.before_close(lambda: panel.close_file(self)))
        self.tab.append(select)
        self.tab.append(close)

    def before_close(self, proceed):
        proceed()


class Editor(FileTab):
    def __init__(self, panel, doc: Document):
        super().__init__(panel, doc.path, "text-x-generic-symbolic")
        self.doc = doc
        language = source_language(doc)
        if language is None:
            self.view = Gtk.TextView()
        else:
            buffer = GtkSource.Buffer.new_with_language(language)
            apply_scheme(buffer, Adw.StyleManager.get_default().get_dark())
            self.view = GtkSource.View.new_with_buffer(buffer)
        self.view.set_monospace(True)
        self.view.set_left_margin(12)
        self.view.set_right_margin(12)
        self.view.set_top_margin(10)
        self.view.set_bottom_margin(10)
        self.view.set_wrap_mode(Gtk.WrapMode.NONE)
        self.page = Gtk.ScrolledWindow(child=self.view)
        self.buffer = self.view.get_buffer()
        self.buffer.set_text(doc.text)
        self.buffer.place_cursor(self.buffer.get_start_iter())
        self.buffer.set_modified(False)
        self.buffer.set_enable_undo(True)
        if Path(doc.path).suffix.lower() in {".md", ".markdown", ".mkd"}:
            self.page = MarkdownPage(self)
        # Capture before WebKit handles the key, including when it is created lazily.
        keys = Gtk.ShortcutController()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.add_shortcut(Gtk.Shortcut(trigger=Gtk.ShortcutTrigger.parse_string("<Control>s"),
                                      action=Gtk.CallbackAction.new(lambda *_a: self.save() or True)))
        self.page.add_controller(keys)

        self.buffer.connect("modified-changed", self._modified)

    def _modified(self, buffer):
        self.dot.set_visible(buffer.get_modified())
        if self.panel.active_file is self:
            self.panel.save_btn.set_sensitive(buffer.get_modified())

    def save(self) -> bool:
        if not self.buffer.get_modified():
            return True
        text = self.buffer.get_text(*self.buffer.get_bounds(), True)
        try:
            self.doc = self.win.ws.save_document(self.doc, text)
        except (FileChanged, FileNotFoundError):
            self.win.alert(_("File changed on disk"),
                           _("The file changed or moved. Your edits are still in this tab. "
                             "Copy them before closing it."))
            return False
        except (OSError, OpError) as exc:
            self.win.show_error(exc)
            return False
        self.buffer.set_modified(False)
        self.win.toast(_("Saved {name}").format(name=Path(self.doc.path).name))
        return True

    def before_close(self, proceed):
        if not self.buffer.get_modified():
            proceed()
            return

        def respond(choice):
            if choice == "discard" or self.save():
                proceed()

        dialogs.confirm(self.win, _("Save changes to {name}?").format(name=Path(self.doc.path).name),
                        self.win.display_path(self.doc.path),
                        [("discard", _("Discard Changes"), "destructive"),
                         ("save", _("Save"), "suggested")], respond)
