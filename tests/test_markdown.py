import os
import subprocess
import sys
from html import escape

import pytest

from arboretum import markdown
from arboretum.config import Config, State
from arboretum.tree import Tree
from arboretum.workspace import Workspace

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Debian terminal panel dependency")


def render(text):
    return markdown.render(text, "docs/main.md", lambda path: None, lambda lang, code: escape(code))


def test_unicode_headings_and_links():
    body, links = render("# Türkçe **Başlık**\n\n# Türkçe Başlık\n\n[git](#türkçe-başlık) "
                         "[local](../other%20file.md) [site](https://example.org)")
    assert '<h1 id="türkçe-başlık">Türkçe <strong>Başlık</strong>' in body
    assert 'id="türkçe-başlık-1"' in body
    assert 'href="#t%C3%BCrk%C3%A7e-ba%C5%9Fl%C4%B1k"' in body
    assert 'href="https://example.org"' in body
    assert links == {"arboretum-link:0": "other file.md"}


def test_lists_quotes_and_tables():
    body, _ = render("3. three\n4. four\n\n- [x] yes\n- [ ] no\n\n> quote\n\n"
                     "| A | B |\n|---|---|\n| x | y |")
    assert '<ol start="3">' in body
    assert 'type="checkbox"' in body and 'checked' in body
    assert "<th>A</th>" in body and "<td>x</td>" in body
    assert "<blockquote>" in body


def test_code_and_html_stay_literal_and_remote_images_are_removed():
    body, links = render("```python\nif x < y:\n    print('&')\n```\n\n"
                         "<script>hello()</script>\n\n![alt](https://example.org/track) "
                         "[bad](javascript:alert) [file](file:///etc/passwd)")
    assert "if x &lt; y:" in body
    assert "&lt;script&gt;hello()&lt;/script&gt;" in body
    assert 'alt="alt"' in body
    assert "src=" not in body and "href=" not in body and not links


@pytest.mark.parametrize("url", ["/absolute", "../../escape", "%2e%2e/%2e%2e/secret", ".git/config",
                                 "//server/path", "file:///tmp/pic", "data:image/png", "a%5cb", "%00"])
def test_reject_unsafe_relative_paths(url):
    assert markdown.local_path("docs/main.md", url) is None


def test_only_safe_bounded_local_images_are_embedded(tmp_path):
    ws = Workspace(Config(root=str(tmp_path)), Tree(), State())
    (tmp_path / "doc.md").write_text("![ok](img.png)")
    (tmp_path / "img.png").write_bytes(b"test")
    (tmp_path / "link.png").symlink_to("img.png")
    doc = ws.open_document("doc.md")
    body, _ = markdown.render(doc.text, doc.path, lambda path: ws.preview_image(doc, path, 4), None)
    assert 'src="data:image/png;base64,dGVzdA=="' in body
    assert ws.preview_image(doc, "img.png", 3) is None
    assert ws.preview_image(doc, "link.png", 10) is None
    ws.cfg.exclude = ["img.png"]
    assert ws.preview_image(doc, "img.png", 10) is None


def test_markdown_header_modes():
    # WebKit starts helper processes and threads. Keep them out of the
    # process that later forks the tray's private D-Bus watcher.
    gi = pytest.importorskip("gi")
    try:
        gi.require_version("WebKit", "6.0")
        gi.require_version("GtkSource", "5")
    except ValueError:
        pytest.skip("needs WebKitGTK 6")
    if not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
        pytest.skip("needs a GTK display")
    subprocess.run([sys.executable, "-c", "import runpy, sys; runpy.run_path(sys.argv[1])['_modes']()",
                    __file__], check=True, timeout=30)


def _modes():
    from types import SimpleNamespace

    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gdk, Gtk

    if Gdk.Display.get_default() is None:
        pytest.skip("needs a GTK display")
    from arboretum.gui import preview

    Adw.init()
    editor = SimpleNamespace(view=Gtk.TextView(), path="README.md")
    editor.buffer = editor.view.get_buffer()
    editor.buffer.set_text("# Draft")
    editor.page = Gtk.ScrolledWindow(child=editor.view)
    page = preview.MarkdownPage(editor)
    switch = Gtk.StackSwitcher(stack=page.stack)
    edit, read = list(switch)
    assert edit.get_child().get_icon_name() == "document-edit-symbolic"
    assert read.get_child().get_icon_name() == "view-reveal-symbolic"
    assert (edit.get_tooltip_text(), read.get_tooltip_text()) == (preview._("Edit"), preview._("Preview"))
    assert page.web is None
    read.set_active(True)
    assert editor.view is page.web
    assert not page.web.get_settings().get_enable_javascript()
    assert "default-src 'none'" in preview.page_html("", False)
    assert "<span" in preview.highlight("python", "print(1)")
    edit.set_active(True)
    assert editor.view is page.source
    assert editor.buffer.get_modified()
