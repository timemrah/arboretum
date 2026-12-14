"""A read-only Markdown view paired with the editor's original buffer."""

from gi.repository import Gtk, Pango

from arboretum import markdown
from arboretum.gui.i18n import _


def formatted_buffer(source: str) -> Gtk.TextBuffer:
    text, ranges = markdown.preview(source)
    buf = Gtk.TextBuffer(enable_undo=False)
    buf.set_text(text)
    for tag, scale in zip(markdown.HEADINGS, (1.8, 1.5, 1.3, 1.2, 1.1, 1.0), strict=True):
        buf.create_tag(tag, weight=700, scale=scale, pixels_above_lines=5)
    buf.create_tag("strong", weight=700)
    buf.create_tag("th", weight=700)
    buf.create_tag("em", style=Pango.Style.ITALIC)
    buf.create_tag("del", strikethrough=True)
    buf.create_tag("a", underline=Pango.Underline.SINGLE)
    buf.create_tag("blockquote", left_margin=36, style=Pango.Style.ITALIC)
    buf.create_tag("code", family="monospace", background="rgba(128,128,128,0.16)")
    buf.create_tag("pre", left_margin=30, paragraph_background="rgba(128,128,128,0.12)",
                   pixels_above_lines=3, pixels_below_lines=3)
    for tag, start, end in ranges:
        buf.apply_tag_by_name(tag, buf.get_iter_at_offset(start), buf.get_iter_at_offset(end))
    buf.place_cursor(buf.get_start_iter())
    return buf


class MarkdownPage(Gtk.Box):
    def __init__(self, editor):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.editor = editor
        self.source = editor.view
        self.reader = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR,
                                   left_margin=18, right_margin=18, top_margin=16, bottom_margin=16,
                                   pixels_below_lines=2)
        self.stack = Gtk.Stack(vexpand=True)
        self.stack.add_titled(editor.page, "edit", _("Edit"))
        self.stack.add_titled(Gtk.ScrolledWindow(child=self.reader), "preview", _("Preview"))
        self.append(Gtk.StackSwitcher(stack=self.stack, halign=Gtk.Align.CENTER,
                                      margin_top=6, margin_bottom=6))
        self.append(self.stack)
        self.stack.connect("notify::visible-child-name", self._switch)

    def _switch(self, stack, _prop):
        if stack.get_visible_child_name() == "preview":
            buf = self.editor.buffer
            try:
                rendered = formatted_buffer(buf.get_text(*buf.get_bounds(), True))
            except (OSError, ValueError):
                stack.set_visible_child_name("edit")
                self.editor.win.alert(_("Preview unavailable"), _("Could not render this Markdown file."))
                return
            self.reader.set_buffer(rendered)
            self.editor.view = self.reader
        else:
            self.editor.view = self.source
        self.editor.view.grab_focus()
