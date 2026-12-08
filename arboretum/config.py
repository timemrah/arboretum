"""Per-machine files: config, active tree, merge base, state (ARCHITECTURE "Local").

All JSON, written atomically: a crash or a sync tool reading mid-write must
never see half a file.
"""

from __future__ import annotations

import json
import os
import socket
import tempfile
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from arboretum import levels
from arboretum.tree import Tree


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(base) / "arboretum"


def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return Path(base) / "arboretum"


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def _read_json(path: Path) -> object | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def _write_json(path: Path, data: object) -> None:
    atomic_write(path, json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n")


INTERVAL_MIN, INTERVAL_MAX = 1, 24 * 60      # minutes


def valid_interval(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and INTERVAL_MIN <= value <= INTERVAL_MAX


@dataclass
class Config:
    machine_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    machine_name: str = field(default_factory=socket.gethostname)
    root: str | None = None
    sync_interval_minutes: int = 15     # automatic sync of folders set to On (D33, D63)
    check_interval_minutes: int = 15    # looking at every downloaded repo's remote (D60, D63)
    levels: dict[str, dict] = field(default_factory=dict)
    exclude: list[str] = field(default_factory=list)   # root-relative, never read
    store: dict | None = None
    version: int = 1

    @property
    def root_path(self) -> Path | None:
        return Path(self.root) if self.root else None

    @classmethod
    def load(cls) -> Config:
        data = _read_json(config_dir() / "config.json")
        if not isinstance(data, dict):
            cfg = cls()
            cfg.save()          # machine id is generated once and kept
            return cfg
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        if isinstance(known.get("levels"), dict):
            known["levels"] = levels.migrate(known["levels"])   # triggers are gone (D54)
        for key in ("sync_interval_minutes", "check_interval_minutes"):
            if key in known and not valid_interval(known[key]):
                del known[key]          # a hand-edited value the app cannot use: the default
        return cls(**known)

    def save(self) -> None:
        _write_json(config_dir() / "config.json", asdict(self))


@dataclass
class State:
    orphans: list[str] = field(default_factory=list)
    last_sync: dict[str, dict] = field(default_factory=dict)
    last_check: str | None = None       # when the remotes were last looked at (D60)

    @classmethod
    def load(cls) -> State:
        data = _read_json(state_dir() / "state.json")
        if not isinstance(data, dict):
            return cls()
        check = data.get("last_check")
        return cls(orphans=list(data.get("orphans", [])),
                   last_sync=dict(data.get("last_sync", {})),
                   last_check=check if isinstance(check, str) else None)

    def save(self) -> None:
        _write_json(state_dir() / "state.json", asdict(self))


def load_ui() -> dict:
    """Window layout the user set by hand (panel widths). Kept apart from
    state.json, which worker threads write."""
    try:
        data = _read_json(state_dir() / "ui.json")
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_ui(data: dict) -> None:
    _write_json(state_dir() / "ui.json", data)


def load_repo_cache() -> list[dict] | None:
    """The user's GitHub repo list as last fetched (D57). Names and URLs only;
    never a token."""
    try:
        data = _read_json(state_dir() / "repos.json")
    except (OSError, ValueError):
        return None
    repos = data.get("repos") if isinstance(data, dict) else None
    return repos if isinstance(repos, list) else None


def save_repo_cache(repos: list[dict]) -> None:
    _write_json(state_dir() / "repos.json", {"repos": repos})


def clear_repo_cache() -> None:
    try:
        (state_dir() / "repos.json").unlink()
    except FileNotFoundError:
        pass


def load_tree(name: str = "tree.json") -> Tree | None:
    data = _read_json(config_dir() / name)
    return None if data is None else Tree.from_json(data)


def save_tree(tree: Tree, name: str = "tree.json") -> None:
    atomic_write(config_dir() / name, tree.dumps())


def load_base() -> Tree | None:
    return load_tree("tree-base.json")


def save_base(tree: Tree) -> None:
    save_tree(tree, "tree-base.json")


def clear_base() -> None:
    (config_dir() / "tree-base.json").unlink(missing_ok=True)
