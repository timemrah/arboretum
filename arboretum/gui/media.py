"""Read-only image and video tabs in the terminal panel."""

from pathlib import Path

from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk

from arboretum.gui.editor import FileTab
from arboretum.gui.i18n import _


class MediaTab(FileTab):
    def __init__(self, panel, path: str, target: Path, kind: str):
        super().__init__(panel, path, f"{kind}-x-generic-symbolic")
        self.page = Gtk.Stack()
        file = Gio.File.new_for_path(str(target))
        if kind == "video":
            self.view = Gtk.Video(autoplay=False)
            self.page.add_child(self.view)
            self.stream = Gtk.MediaFile.new_for_file(file)
            self.view.set_media_stream(self.stream)
            self.view.connect("unmap", lambda *_a: self.stream.pause())
            self.stream.connect("notify::error", self._video_error)
            self._video_error(self.stream)
        else:
            self.view = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.CONTAIN,
                                    alternative_text=target.name)
            self.page.add_child(self.view)
            self.cancel = Gio.Cancellable()
            stream = file.read(None)
            GdkPixbuf.Pixbuf.new_from_stream_async(stream, self.cancel, self._loaded)

    def _loaded(self, _source, result):
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_stream_finish(result)
        except GLib.Error:
            if not self.cancel.is_cancelled():
                self._error()
            return
        self.view.set_paintable(Gdk.Texture.new_for_pixbuf(pixbuf.apply_embedded_orientation()))

    def _video_error(self, stream, *_a):
        if stream.get_error():
            self._error()

    def _error(self):
        if self.page.get_child_by_name("error") is not None:
            return
        button = Gtk.Button(label=_("Open in Default App"), halign=Gtk.Align.CENTER, css_classes=["pill"])
        button.connect("clicked", lambda *_a: self.win.on_open(self.path))
        self.page.add_named(Adw.StatusPage(icon_name=self.icon, title=_("Preview unavailable"),
                                           child=button, css_classes=["compact"]), "error")
        self.page.set_visible_child_name("error")

    def before_close(self, proceed):
        if isinstance(self.view, Gtk.Video):
            self.stream.pause()
            self.stream.clear()
        else:
            self.cancel.cancel()
        proceed()
