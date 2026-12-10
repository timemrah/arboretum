"""Shared fixtures. Tests never touch the network, the user's git config, or
their real Arboretum config: everything lives under tmp_path."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from arboretum import auth, autostart, engine, github

# GUI strings stay in English in tests, whatever the machine's locale; set
# before any test module imports arboretum.gui.i18n.
os.environ["ARBORETUM_LOCALEDIR"] = os.devnull


def git(*args: str, cwd: Path | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text("[user]\n\tname = Test\n\temail = test@example.invalid\n"
                         "[init]\n\tdefaultBranch = main\n"
                         "[protocol \"file\"]\n\tallow = always\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg-state"))
    return tmp_path


@pytest.fixture(autouse=True)
def keyring(monkeypatch: pytest.MonkeyPatch) -> auth.MemoryStore:
    """No test reads the real keyring, the user's gh login or the network."""
    store = auth.MemoryStore()
    monkeypatch.setattr(auth, "default_store", lambda: store)
    monkeypatch.setattr(auth, "gh_token", lambda host: None)
    # A half clone left behind goes to the real trash in the app; in tests it
    # lives under tmp_path and is simply removed.
    monkeypatch.setattr(engine, "discard", lambda p: shutil.rmtree(p))
    # On Windows start at login is a real registry value: a test-only name.
    if os.name == "nt":
        monkeypatch.setattr(autostart, "APP_ID", f"io.github.timemrah.Arboretum.Test{os.getpid()}")

    def no_network(*args):
        raise AssertionError("tests must not reach the network")
    monkeypatch.setattr(github, "urllib_transport", no_network)
    return store


class Remote:
    """A bare repo plus a helper clone used to push commits 'from elsewhere'."""

    def __init__(self, base: Path, name: str):
        self.bare = base / "remotes" / f"{name}.git"
        self.bare.parent.mkdir(parents=True, exist_ok=True)
        git("init", "--bare", "-q", "-b", "main", str(self.bare))
        self.work = base / "elsewhere" / name
        git("clone", "-q", str(self.bare), str(self.work))
        self.commit("README", "hello\n", "initial")
        git("push", "-q", "origin", "main", cwd=self.work)

    @property
    def url(self) -> str:
        return str(self.bare)

    def commit(self, name: str, content: str, msg: str) -> None:
        (self.work / name).write_text(content)
        git("add", name, cwd=self.work)
        git("commit", "-q", "-m", msg, cwd=self.work)

    def push_change(self, name: str, content: str, msg: str = "change") -> None:
        git("pull", "-q", "--rebase", cwd=self.work)
        self.commit(name, content, msg)
        git("push", "-q", "origin", "main", cwd=self.work)

    def head(self) -> str:
        return git("rev-parse", "main", cwd=self.bare)


@pytest.fixture
def make_remote(tmp_path: Path):
    def make(name: str = "repo") -> Remote:
        return Remote(tmp_path, name)
    return make


@pytest.fixture
def fake_trash(tmp_path: Path):
    """Records trashed paths and moves them aside instead of using the real trash."""
    bin_ = tmp_path / "trash-bin"
    bin_.mkdir()
    trashed: list[Path] = []

    def trash(path: Path) -> None:
        trashed.append(path)
        path.rename(bin_ / f"{len(trashed)}-{path.name}")
    trash.trashed = trashed
    return trash
