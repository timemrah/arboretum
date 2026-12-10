"""Platform differences (D87). Pure rules run everywhere; the Windows pieces
run on the Windows CI job against the runner's real APIs, with test-only
names so a developer's own login and Run key are never touched."""

import os
import subprocess
import sys
import time

import pytest

from arboretum import auth, autostart, disk, system, trash
from arboretum.tree import Tree

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows API")


@pytest.mark.parametrize("name, ok", [
    ("web", True), ("my project", True), ("çalışma", True), ("v1.2", True),
    ("a:b", False), ("what?", False), ("x|y", False), ('say "hi"', False), ("back\\slash", False),
    ("CON", False), ("con.txt", False), ("LPT1", False), ("COM9.tar.gz", False), ("CONSOLE", True),
    ("trailing.", False), ("trailing ", False), ("tab\there", False),
])
def test_windows_name_rules(name, ok):
    assert (system.windows_name_problem(name) is None) == ok


def test_same_or_inside_needs_a_separator(tmp_path):
    base = str(tmp_path / "root")
    assert system.same_or_inside(base, base)
    assert system.same_or_inside(os.path.join(base, "a", "b"), base)
    assert not system.same_or_inside(base + "2", base)
    assert not system.same_or_inside(str(tmp_path), base)
    assert system.same_path(base + os.sep, base)


def test_drive_root():
    assert system.is_drive_root(os.path.abspath(os.sep))
    assert not system.is_drive_root(os.path.abspath(os.path.join(os.sep, "x")))


def test_xdg_variables_win_everywhere(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "s"))
    assert system.config_dir() == tmp_path / "c" / "arboretum"
    assert system.state_dir() == tmp_path / "s" / "arboretum"


def test_windows_folders_without_xdg(tmp_path, monkeypatch):
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.setattr(system, "IS_WINDOWS", True)
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert system.config_dir() == tmp_path / "Roaming" / "Arboretum"
    assert system.state_dir() == tmp_path / "Local" / "Arboretum"


def test_tree_names_windows_cannot_hold_are_unsafe_there(tmp_path, monkeypatch):
    monkeypatch.setattr(system, "IS_WINDOWS", True)
    t = Tree()
    t.place("WEB/a:b", "https://github.com/o/ab.git")
    assert disk.probe(tmp_path, t.entries["WEB/a:b"]) == disk.DiskState.UNSAFE
    with pytest.raises(disk.UnsafePath, match="cannot exist on Windows"):
        disk.safe_path(tmp_path, "CON/x")


def test_stop_tree_ends_a_child(tmp_path):
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                            stdin=subprocess.DEVNULL, **system.child_kwargs())
    start = time.monotonic()
    system.stop_tree(proc)
    proc.wait(20)
    assert time.monotonic() - start < 20


def test_autostart_value_quotes_the_path():
    assert autostart.win_value(r"C:\Program Files\Arboretum\arboretum.exe") == \
        r'"C:\Program Files\Arboretum\arboretum.exe" --background'


# --- real Windows APIs --------------------------------------------------------

@windows_only
def test_credential_manager_round_trip():
    store, host = auth.WindowsCredentialStore(), f"arboretum-test-{os.getpid()}.invalid"
    try:
        assert store.lookup(host) is None
        store.store(host, "tok-ğüş-123")
        assert store.lookup(host) == "tok-ğüş-123"
    finally:
        store.clear(host)
    assert store.lookup(host) is None
    store.clear(host)           # clearing twice is fine


@windows_only
def test_recycle_bin_keeps_the_folder(tmp_path):
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "f.txt").write_text("x", encoding="utf-8")
    trash.trash(victim)
    assert not victim.exists()


@windows_only
def test_run_key_entry_is_ours_only(monkeypatch):
    try:
        autostart.set_enabled(True, r"C:\x\arboretum.exe")
        assert autostart.enabled()
    finally:
        autostart.set_enabled(False)
    assert not autostart.enabled()


@windows_only
def test_junction_is_never_followed(tmp_path):
    import _winapi
    root, outside = tmp_path / "root", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    _winapi.CreateJunction(str(outside), str(root / "WEB"))
    assert system.is_link(root / "WEB")
    with pytest.raises(disk.UnsafePath):
        disk.safe_path(root, "WEB/site")
    t = Tree()
    t.add_folder("WEB/deeper")
    disk.ensure_tree(root, t)
    assert not any(outside.iterdir())


@windows_only
def test_windows_system_folders_cannot_be_the_root():
    from arboretum.workspace import OpError, check_root
    for bad in ("C:\\", os.environ.get("SystemRoot", r"C:\Windows"), os.path.expanduser("~")):
        with pytest.raises(OpError):
            check_root(bad)


def test_windows_display_language_picks_the_translation():
    from arboretum.gui.i18n import windows_languages
    assert windows_languages(0x041F) == ["tr_TR", "tr"]
    assert windows_languages(0x0409) == ["en_US", "en"]
    assert windows_languages(0x7FFF_FFFF) is None


def test_outside_terminal_prefers_windows_terminal(monkeypatch):
    monkeypatch.setattr(system, "IS_MACOS", False)
    found = {"wt": r"C:\wt.exe", "powershell": r"C:\ps.exe", "cmd": r"C:\cmd.exe"}
    argv, console = system.terminal_command(r"C:\p\a;b", found.get)
    assert argv == [r"C:\wt.exe", "-d", r"C:\p\a\;b"] and not console
    del found["wt"]
    assert system.terminal_command(r"C:\p", found.get) == ([r"C:\ps.exe", "-NoExit"], True)
    del found["powershell"]
    assert system.terminal_command(r"C:\p", found.get) == ([r"C:\cmd.exe"], True)
    with pytest.raises(OSError):
        system.terminal_command(r"C:\p", {}.get)
