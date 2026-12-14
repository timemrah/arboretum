"""Read-only Markdown preview. The source buffer remains authoritative."""

from functools import cache
from html import escape
from pathlib import Path

import gi
from gi.repository import Adw, GLib, Gtk

from arboretum import markdown
from arboretum.gui.i18n import _
from arboretum.workspace import OpError


@cache
def stylesheet():
    return (Path(__file__).parent / "github-markdown-css" / "github-markdown.css").read_text()


def highlight(language, text):
    from arboretum.gui.editor import GtkSource, apply_scheme

    if GtkSource is None or len(text) > 65536:
        return escape(text)
    name = language.lower()
    name = {"python": "python3", "py": "python3", "bash": "sh", "shell": "sh",
            "javascript": "js", "ts": "typescript", "c++": "cpp", "rb": "ruby"}.get(name, name)
    lang = GtkSource.LanguageManager.get_default().get_language(name)
    if not lang:
        return escape(text)
    buf = GtkSource.Buffer.new_with_language(lang)
    apply_scheme(buf, Adw.StyleManager.get_default().get_dark())
    buf.set_text(text)
    buf.ensure_highlight(*buf.get_bounds())
    pos = buf.get_start_iter()
    spans = []
    while not pos.is_end():
        start = pos.get_offset()
        styles = []
        for tag in pos.get_tags():
            if tag.props.foreground_set:
                styles.append("color:" + tag.props.foreground_rgba.to_string())
            if tag.props.weight_set:
                styles.append(f"font-weight:{tag.props.weight}")
        if not pos.forward_to_tag_toggle(None):
            pos = buf.get_end_iter()
        part = escape(text[start:pos.get_offset()])
        if styles:
            part = f'<span style="{";".join(styles)}">{part}</span>'
        spans.append(part)
    return "".join(spans)


def page_html(body, dark):
    # Inline only the matching color rules, including when Adwaita overrides
    # the desktop preference. No script, external stylesheet or file access.
    css = stylesheet()
    for scheme in ("light", "dark"):
        media = "all" if (scheme == "dark") == dark else "not all"
        css = css.replace(f"@media (prefers-color-scheme: {scheme})", f"@media {media}")
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:;
style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<style>{css}
body.markdown-body {{box-sizing:border-box; margin:auto; max-width:980px;
padding:clamp(14px,4vw,36px); overflow-wrap:anywhere;}}
.markdown-body img {{max-width:100%;height:auto}}
.markdown-body pre {{overflow:auto}}
.markdown-body li.task-list-item {{list-style:none}}
</style></head><body class="markdown-body">{body}</body></html>"""


class MarkdownPage(Gtk.Box):
    def __init__(self, editor):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.editor = editor
        self.source = editor.view
        self.reader = Gtk.Box()
        self.web = None
        self.links = {}
        self.stack = Gtk.Stack(vexpand=True)
        edit = self.stack.add_titled(editor.page, "edit", _("Edit"))
        edit.set_icon_name("document-edit-symbolic")
        preview = self.stack.add_titled(self.reader, "preview", _("Preview"))
        preview.set_icon_name("view-reveal-symbolic")
        self.append(self.stack)
        self.stack.connect("notify::visible-child-name", self._switch)

    def _create_web(self):
        gi.require_version("WebKit", "6.0")
        from gi.repository import WebKit

        settings = WebKit.Settings(enable_javascript=False, enable_javascript_markup=False,
                                   enable_html5_local_storage=False, enable_media=False,
                                   allow_file_access_from_file_urls=False)
        self.web = WebKit.WebView(settings=settings, network_session=WebKit.NetworkSession.new_ephemeral(),
                                  hexpand=True, vexpand=True)
        self.web.connect("decide-policy", self._policy)
        self.web.connect("context-menu", lambda *_: True)
        self.reader.append(self.web)

    def _policy(self, _web, decision, kind):
        from gi.repository import WebKit

        if kind == WebKit.PolicyDecisionType.RESPONSE:
            return False
        action = decision.get_navigation_action()
        uri = action.get_request().get_uri()
        if kind == WebKit.PolicyDecisionType.NAVIGATION_ACTION and (
                uri == "about:blank" or uri.startswith("about:blank#")):
            return False
        decision.ignore()
        if action.is_user_gesture() and action.get_navigation_type() == WebKit.NavigationType.LINK_CLICKED:
            self._follow(uri)
        return True

    def _follow(self, uri):
        if markdown.web_link(uri):
            Gtk.UriLauncher.new(uri).launch(self.editor.win, None, None, None)
        elif uri in self.links:
            win = self.editor.win
            try:
                if self.editor.root != win.ws.root or not self.editor.panel.open_file(self.links[uri]):
                    win.toast(_("Preview unavailable"))
            except (OpError, OSError, GLib.Error) as exc:
                win.show_error(exc)

    def refresh(self):
        if self.stack.get_visible_child_name() != "preview":
            return
        budget = 16 * 1024 * 1024

        def image(path):
            nonlocal budget
            data = self.editor.win.ws.preview_image(self.editor.doc, path, min(budget, 8 * 1024 * 1024))
            if data:
                budget -= len(data)
            return data

        buf = self.editor.buffer
        body, self.links = markdown.render(buf.get_text(*buf.get_bounds(), True),
                                           self.editor.path, image, highlight)
        self.web.load_html(page_html(body, Adw.StyleManager.get_default().get_dark()), None)

    def _switch(self, stack, _prop):
        if stack.get_visible_child_name() == "preview":
            try:
                if self.web is None:
                    self._create_web()
                self.refresh()
            except (ImportError, OSError, ValueError, GLib.Error):
                stack.set_visible_child_name("edit")
                self.editor.win.alert(_("Preview unavailable"), _("Could not render this Markdown file."))
                return
            self.editor.view = self.web
        else:
            self.editor.view = self.source
        self.editor.view.grab_focus()
