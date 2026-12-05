"""GUI helpers that need no display."""

import pytest

from arboretum.config import Config, State
from arboretum.syncrules import RepoStatus
from arboretum.tree import Tree
from arboretum.workspace import OpError, Workspace

labels = pytest.importorskip("arboretum.gui.labels")


def test_repo_detail_words():
    st = RepoStatus(branch="main", upstream="origin/main", ahead=2, behind=0, changed=1,
                    untracked=0, conflicted=0, in_progress=None, initial=False)
    assert labels.repo_detail(st) == "main · 2 commits to push · 1 change"
    clean = RepoStatus(branch="main", upstream="origin/main", ahead=0, behind=0, changed=0,
                       untracked=0, conflicted=0, in_progress=None, initial=False)
    assert labels.repo_detail(clean) == "main · up to date"


def test_valid_names():
    dialogs = pytest.importorskip("arboretum.gui.dialogs")
    assert dialogs.valid_name("WEB")
    assert not any(dialogs.valid_name(n) for n in ("", ".hidden", "a/b"))


def test_excluded_folders_are_validated():
    ws = Workspace(Config(), Tree(), State())
    ws.add_excluded(["SECRET", "SECRET/", "A/B"])
    assert ws.cfg.exclude == ["SECRET", "A/B"]
    with pytest.raises(OpError):
        ws.add_excluded(["../x"])
