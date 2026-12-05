"""Where the tree lives between machines (D27, D28).

Every backend speaks Tree; the rest of the app does not know which one is in
use. Backends: a file (manual export/import) now; a synced-folder file (M5)
and a hosted account (later) plug in here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from arboretum.config import atomic_write
from arboretum.tree import Tree, TreeError

EXTENSION = ".arboretum"


class TreeStore(Protocol):
    def load(self) -> Tree | None: ...
    def save(self, tree: Tree) -> None: ...


class FileStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> Tree | None:
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except UnicodeDecodeError as exc:
            raise TreeError(f"{self.path}: not a text file") from exc
        return Tree.loads(text)

    def save(self, tree: Tree) -> None:
        atomic_write(self.path, tree.dumps())
