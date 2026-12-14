import sys

import pytest

from arboretum.markdown import preview

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Debian terminal panel dependency")


def test_unicode_and_nested_styles():
    text, ranges = preview("# Türkçe 🍃\n\nBir **kalın *söz*** ve ~~eski~~")
    assert text == "Türkçe 🍃\n\nBir kalın söz ve eski"
    assert {name: text[a:b] for name, a, b in ranges} == {
        "h1": "Türkçe 🍃", "strong": "kalın söz", "em": "söz", "del": "eski"}


def test_lists_quotes_and_tables():
    text, ranges = preview("3. three\n4. four\n\n- [x] yes\n- [ ] no\n\n> quote\n\n"
                           "| A | B |\n|---|---|\n| x | y |")
    assert "3. three\n4. four" in text
    assert "☑ yes" in text and "☐ no" in text
    assert "A  │  B\nx  │  y" in text
    assert any(name == "blockquote" and text[a:b] == "quote" for name, a, b in ranges)


def test_code_and_html_are_literal_and_resources_are_not_embedded():
    text, ranges = preview("```python\nif x < y:\n    print('&')\n```\n\n"
                           "<script>hello()</script>\n\n![alt](file:///hidden) [link](https://example.org)")
    assert "if x < y:\n    print('&')" in text
    assert "<script>hello()</script>" in text
    assert text.endswith("alt link")
    assert any(name == "a" and text[a:b] == "link" for name, a, b in ranges)


@pytest.mark.parametrize("source", ["", "  ", "\n\n"])
def test_empty_preview(source):
    assert preview(source) == ("", [])


def test_gtk_preview_uses_character_offsets():
    gtk = pytest.importorskip("gi")
    gtk.require_version("Gtk", "4.0")
    from arboretum.gui.preview import formatted_buffer

    buf = formatted_buffer("# Çiçek\n\n**İçerik**")
    assert buf.get_text(*buf.get_bounds(), True) == "Çiçek\n\nİçerik"
    assert [tag.props.name for tag in buf.get_iter_at_offset(8).get_tags()] == ["strong"]
