import sys

import pytest

from arboretum import autostart

# The XDG entry; Windows uses the Run key (tests/test_system.py).
linux_only = pytest.mark.skipif(sys.platform == "win32", reason="XDG autostart")


@linux_only
def test_start_at_login_writes_and_removes_its_entry(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert not autostart.enabled()
    autostart.set_enabled(True, "/home/u/.local/bin/arboretum")
    text = autostart.path().read_text()
    assert autostart.path() == tmp_path / "autostart/io.github.timemrah.Arboretum.desktop"
    assert "Exec=/home/u/.local/bin/arboretum --background\n" in text
    assert autostart.enabled()
    autostart.set_enabled(False)
    assert not autostart.path().exists() and not autostart.enabled()


@linux_only
def test_an_entry_the_user_made_is_left_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    autostart.path().parent.mkdir(parents=True)
    autostart.path().write_text("[Desktop Entry]\nExec=arboretum\n")
    assert not autostart.enabled()
    autostart.set_enabled(False)
    assert autostart.path().exists()


def test_paths_with_spaces_are_quoted():
    assert 'Exec="/home/a b/arboretum" --background' in autostart.entry("/home/a b/arboretum")
