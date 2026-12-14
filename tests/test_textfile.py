import codecs
import os
import stat

import pytest

from arboretum import textfile
from arboretum.config import Config, State
from arboretum.tree import Tree
from arboretum.workspace import OpError, Workspace


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    return Workspace(Config(root=str(root)), Tree(), State())


@pytest.mark.parametrize("path", ["notes.txt", "README.md", "code.py", "Makefile", "empty"])
def test_open_and_save_text(ws, path):
    target = ws.root / path
    initial = "çığ\n" if path != "empty" else ""
    target.write_bytes(initial.encode())
    # Windows only honors the read-only bit. Compare the mode the filesystem actually kept.
    target.chmod(0o755)
    original_mode = stat.S_IMODE(target.stat().st_mode)
    doc = ws.open_document(path)
    assert doc.text == initial
    doc = ws.save_document(doc, initial + "one")
    ws.save_document(doc, doc.text + " two")
    assert target.read_bytes() == (initial + "one two").encode()
    assert stat.S_IMODE(target.stat().st_mode) == original_mode


def test_preserves_bom_and_crlf(ws):
    target = ws.root / "script"
    target.write_bytes(codecs.BOM_UTF8 + b"hello\r\n")
    doc = ws.open_document("script")
    assert doc.text == "hello\r\n"
    ws.save_document(doc, doc.text + "world\n")
    assert target.read_bytes() == codecs.BOM_UTF8 + b"hello\r\nworld\r\n"


@pytest.mark.parametrize("data", [b"abc\0", b"\xff", b"\x01", b"x" * (textfile.LIMIT + 1)])
def test_not_editable(ws, data):
    (ws.root / "fake.txt").write_bytes(data)
    assert ws.open_document("fake.txt") is None


def test_changed_or_missing_file(ws):
    target = ws.root / "note"
    target.write_bytes(b"one")
    doc = ws.open_document("note")
    target.write_bytes(b"two")
    with pytest.raises(textfile.FileChanged):
        ws.save_document(doc, "three")
    assert target.read_bytes() == b"two"
    target.unlink()
    with pytest.raises(FileNotFoundError):
        ws.save_document(doc, "three")
    assert not list(ws.root.iterdir())


def test_revalidate_location_and_exclusions(ws):
    target = ws.root / "note"
    target.write_bytes(b"one")
    doc = ws.open_document("note")
    ws.cfg.exclude = ["note"]
    with pytest.raises(OpError):
        ws.save_document(doc, "two")
    with pytest.raises(OpError):
        ws.open_document("note")
    ws.cfg.exclude = []
    with pytest.raises(OpError):
        ws.open_document("../note")
    other = ws.root / "other"
    other.mkdir()
    target.rename(other / "note")
    target.symlink_to(other / "note")
    with pytest.raises(OpError):
        ws.open_document("note")
    with pytest.raises(OpError):
        ws.save_document(doc, "two")
    ws.cfg.root = str(other)
    with pytest.raises(textfile.FileChanged):
        ws.save_document(doc, "two")
    assert (other / "note").read_bytes() == b"one"


def test_failed_replace_leaves_original(ws, monkeypatch):
    target = ws.root / "note"
    target.write_bytes(b"one")
    doc = ws.open_document("note")

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(textfile.os, "replace", fail)
    with pytest.raises(OSError):
        ws.save_document(doc, "two")
    # Compare directory entries without mixing MSYS2 and native Windows separators.
    assert os.listdir(ws.root) == ["note"]
    assert target.read_bytes() == b"one"


@pytest.mark.parametrize(("name", "kind"), [
    ("photo.JPG", "image"), ("icon.svg", "image"), ("photo.webp", "image"),
    ("clip.MP4", "video"), ("clip.webm", "video"), ("clip.mkv", "video"),
])
def test_media_paths(ws, name, kind):
    target = ws.root / name
    target.touch()
    assert ws.open_media(name) == (target, kind)
    ws.cfg.exclude = [name]
    with pytest.raises(OpError):
        ws.open_media(name)


def test_media_refuses_link_and_ignores_other_files(ws):
    (ws.root / "folder.png").mkdir()
    (ws.root / "photo.png").symlink_to("folder.png")
    with pytest.raises(OpError):
        ws.open_media("photo.png")
    assert ws.open_media("folder.png") is None
    assert ws.open_media("script.py") is None
    assert ws.open_media("video.mp4.txt") is None
