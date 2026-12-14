"""Syntax highlighting works without creating a window or using a display."""

import pytest

from arboretum.textfile import Document

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from arboretum.gui import editor  # noqa: E402


@pytest.mark.parametrize(("name", "text", "language"), [
    ("notes.md", "# Heading", "markdown"),
    ("guide.MD", "**text**", "markdown"),
    ("example.py", "print(1)", "python3"),
    ("app.js", "const n = 1", "js"),
    ("Makefile", "all:", "makefile"),
    ("script", "#!/bin/bash\necho ok", "sh"),
    ("notes.txt", "some text", None),
])
def test_source_language(tmp_path, name, text, language):
    if editor.GtkSource is None:
        pytest.skip("GtkSourceView not installed")
    doc = Document(tmp_path, "folder/" + name, text.encode())
    detected = editor.source_language(doc)
    assert (detected.get_id() if detected else None) == language


def test_no_typelib_keeps_plain_editor(tmp_path, monkeypatch):
    monkeypatch.setattr(editor, "GtkSource", None)
    assert editor.source_language(Document(tmp_path, "script.py", b"pass")) is None


@pytest.mark.parametrize(("name", "text"), [("file.py", "def hello():\n    pass"), ("file.md", "# Hello")])
def test_highlighting_does_not_edit_source(tmp_path, name, text):
    if editor.GtkSource is None:
        pytest.skip("GtkSourceView not installed")
    doc = Document(tmp_path, name, text.encode())
    buf = editor.GtkSource.Buffer.new_with_language(editor.source_language(doc))
    buf.set_text(text)
    buf.set_modified(False)
    for dark, scheme in [(False, "Adwaita"), (True, "Adwaita-dark")]:
        editor.apply_scheme(buf, dark)
        buf.ensure_highlight(*buf.get_bounds())
        assert buf.get_style_scheme().get_id() == scheme
        assert buf.get_start_iter().get_tags()
        assert buf.get_text(*buf.get_bounds(), True) == text
        assert not buf.get_modified()
