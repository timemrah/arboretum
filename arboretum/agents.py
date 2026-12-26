"""Agent sessions opened by other agents (D119).

Claude Code, Codex and OpenCode start each other without a window
(`codex exec`, `claude -p`, `opencode run`). Who opened whom is not guessed:
every terminal of the panel has an id in its environment (`MARK`), which
everything started in it inherits, also after nohup. An agent also tells its
children its own session id, so a chain of agents is known link by link.

Free of GTK. Reads /proc, so it finds nothing where there is none.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sqlite3
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

MARK = "ARBORETUM_TAB_ID"
# What each agent sets for the commands it runs: its own session's id.
OPENER_IDS = {"claude": "CLAUDE_CODE_SESSION_ID", "codex": "CODEX_THREAD_ID",
              "opencode": "OPENCODE_SESSION_ID"}
_TITLE_LINES = 400      # the task stands near the top of a record


@dataclass(frozen=True)
class Child:
    agent: str
    id: str                             # the agent's own session id
    pid: int
    mark: str                           # the terminal it descends from
    cwd: str
    log: str                            # its record: JSON lines, or OpenCode's database
    started: float = 0                  # clock ticks since boot; only compared
    openers: tuple[tuple[str, str], ...] = ()   # (agent, session id) seen in its environment
    title: str = ""                     # the task's first line


@dataclass(frozen=True)
class Tab:
    """What `opener` has to know of an open terminal."""
    mark: str
    agent: str | None
    folder: str                         # absolute


# --- finding ----------------------------------------------------------------

def watch_dirs(home: Path | None = None, env=os.environ) -> list[Path]:
    """Folders where something changes when an agent starts a session."""
    home = home or Path.home()
    codex = Path(env.get("CODEX_HOME") or home / ".codex")
    locks = codex / "thread-writer-locks"
    claude = Path(env.get("CLAUDE_CONFIG_DIR") or home / ".claude")
    return [locks if locks.is_dir() else codex, claude / "sessions", _opencode_db(home, env).parent]


def _opencode_db(home: Path, env) -> Path:
    return Path(env.get("XDG_DATA_HOME") or home / ".local/share") / "opencode" / "opencode.db"


def scan(marks: Iterable[str], proc: Path = Path("/proc"), home: Path | None = None) -> list[Child]:
    """The sessions running now that an agent opened under one of *marks*."""
    marks, home, out = set(marks), home or Path.home(), []
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return []
    for pid in pids:
        try:
            env = _environ(proc / pid)
            if env.get(MARK) not in marks:
                continue
            openers = tuple((a, env[k]) for a, k in OPENER_IDS.items() if env.get(k))
            if not openers:
                continue        # started by the user, not by an agent
            found = _identify(proc / pid, env, home)
            if found is None:
                continue
            agent, sid, cwd, log = found
            if (agent, sid) in openers:
                continue        # a helper of the session itself
            out.append(Child(agent, sid, int(pid), env[MARK], cwd, log, _started(proc / pid),
                             openers, title(agent, log, sid)))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error):
            continue            # gone meanwhile, or a record in an unknown shape
    # A wrapper and the program it runs may both match: the first is enough.
    first: dict[str, Child] = {}
    for child in sorted(out, key=lambda c: (c.started, c.pid)):
        first.setdefault(child.id, child)
    return list(first.values())


def _environ(p: Path) -> dict[str, str]:
    raw = (p / "environ").read_bytes()
    if MARK.encode() not in raw:        # nearly every process: skip the parsing
        return {}
    return dict(x.split("=", 1) for x in raw.decode("utf-8", "replace").split("\0") if "=" in x)


def _started(p: Path) -> float:
    return float((p / "stat").read_text().rsplit(")", 1)[1].split()[19])


def _boot_time(proc: Path) -> float:
    lines = (proc / "stat").read_text().splitlines()
    return float(next(x for x in lines if x.startswith("btime")).split()[1])


def _identify(p: Path, env: dict, home: Path) -> tuple[str, str, str, str] | None:
    """(agent, session id, folder, record) of a process running a session."""
    argv = (p / "cmdline").read_bytes().decode("utf-8", "replace").split("\0")
    claude = Path(env.get("CLAUDE_CONFIG_DIR") or home / ".claude")
    session = claude / "sessions" / f"{p.name}.json"
    if session.is_file():
        d = json.loads(session.read_text())
        log = next((claude / "projects").glob(f"*/{d['sessionId']}.jsonl"), None)
        return ("claude", d["sessionId"], d["cwd"], str(log)) if log else None
    name = Path(argv[0]).name
    if name == "opencode" and "run" in argv[1:]:
        cwd, db = os.readlink(p / "cwd"), _opencode_db(home, env)
        since = _boot_time(p.parent) + _started(p) / os.sysconf("SC_CLK_TCK")
        sid = _opencode_session(db, cwd, since)
        return ("opencode", sid, cwd, str(db)) if sid else None
    # The app server serves every interactive Codex; those have their own tabs.
    if "codex" not in argv[0] or "app-server" in argv:
        return None
    for fd in os.listdir(p / "fd"):
        try:
            log = os.readlink(p / "fd" / fd)
        except OSError:
            continue
        if Path(log).name.startswith("rollout-") and log.endswith(".jsonl"):
            with open(log, encoding="utf-8") as f:
                meta = json.loads(f.readline())["payload"]
            if meta.get("source") == "exec":
                return "codex", meta["id"], meta["cwd"], log
    return None


def _read_db(db: Path | str) -> sqlite3.Connection:
    return sqlite3.connect(Path(db).as_uri() + "?mode=ro", uri=True, timeout=1)


def _opencode_session(db: Path, cwd: str, since: float) -> str | None:
    """`opencode run` does not say which session is its own: the first one
    created in its folder once it had started."""
    con = _read_db(db)
    try:
        row = con.execute("SELECT id FROM session_v2 WHERE directory = ? AND time_created >= ? "
                          "AND parent_id IS NULL ORDER BY time_created LIMIT 1",
                          (cwd, (since - 1) * 1000)).fetchone()
    finally:
        con.close()
    return row[0] if row else None


def title(agent: str, log: str, sid: str) -> str:
    """The first line of the task the session was given; "" when not there yet."""
    if agent == "opencode":
        steps = opencode_steps(log, sid)
    else:
        steps = _file_steps(agent, log)
    text = next((t for kind, t in steps if kind == "user"), "")
    return next((" ".join(line.split()) for line in text.splitlines() if line.strip()), "")


def _file_steps(agent: str, log: str) -> Iterator[tuple[str, str]]:
    with open(log, encoding="utf-8", errors="replace") as f:
        for line in islice(f, _TITLE_LINES):
            yield from steps_of(agent, line)


# --- who opened it ----------------------------------------------------------

def opener(child: Child, children: Iterable[Child], tabs: Iterable[Tab],
           folder_of=lambda agent, sid: None) -> str | None:
    """Id of the child session, or mark of the terminal, that opened *child*.

    With several agents in the chain the innermost one opened it: the known
    session started last. Codex and OpenCode run their commands in a server
    shared by all their windows, whose environment can be that of another
    tab; then the tab of that agent in the session's own folder
    (*folder_of*) is taken before the mark."""
    ids = {sid for _a, sid in child.openers}
    known = [c for c in children if c.id in ids and c.id != child.id]
    if known:
        return max(known, key=lambda c: c.started).id
    tabs = list(tabs)
    marked = next((t for t in tabs if t.mark == child.mark), None)
    for agent, sid in child.openers:
        if agent == "claude":
            continue            # runs its commands itself: the mark is right
        folder = folder_of(agent, sid)
        if folder is None or (marked and marked.agent == agent and marked.folder == folder):
            continue
        other = next((t for t in tabs if t.agent == agent and t.folder == folder), None)
        if other is not None:
            return other.mark
    return marked.mark if marked else None


def session_folder(agent: str, sid: str, home: Path | None = None) -> str | None:
    """The folder an interactive Codex or OpenCode session works in."""
    home = home or Path.home()
    try:
        if agent == "codex":
            top = Path(os.environ.get("CODEX_HOME") or home / ".codex") / "sessions"
            log = next(top.glob(f"*/*/*/rollout-*{sid}.jsonl"), None)
            if log is None:
                return None
            with open(log, encoding="utf-8") as f:
                return json.loads(f.readline())["payload"]["cwd"]
        if agent == "opencode":
            con = _read_db(_opencode_db(home, os.environ))
            try:
                row = con.execute("SELECT directory FROM session_v2 WHERE id = ?", (sid,)).fetchone()
            finally:
                con.close()
            return row[0] if row else None
    except (OSError, ValueError, KeyError, sqlite3.Error):
        pass
    return None


def nest(order: list, opener_of) -> list:
    """*order* with every opened session right after its opener and what that
    one opened before it."""
    under: dict = {}
    tops = []
    for item in order:
        parent = opener_of(item)
        if parent is not None and parent in order:
            under.setdefault(parent, []).append(item)
        else:
            tops.append(item)
    out: list = []

    def add(item):
        out.append(item)
        for sub in under.get(item, ()):
            add(sub)

    for item in tops:
        add(item)
    return out


# --- what an open agent says of itself -----------------------------------------

# What the agents put before their window title while they work: Claude Code
# half circles, Codex (and older Claude Code) braille dots.
_WORKING = re.compile(r"^[\u25d0-\u25d3\u2800-\u28ff]\s*")
_IDLE = re.compile(r"^[^\w\s]\s+")
_SHELL_TITLE = re.compile(r"^[\w.-]+@[\w.-]+:")


def read_title(agent: str, raw: str) -> tuple[str, bool | None]:
    """(subject, working) from the window title an agent sets (D120): "" for
    no subject yet, None where the title does not tell."""
    raw = raw.strip()
    if not raw or _SHELL_TITLE.match(raw):      # the agent has quit
        return "", None
    if agent == "opencode":                     # "OC | subject", no activity
        return (raw[5:], None) if raw.startswith("OC | ") else ("", None)
    text = _WORKING.sub("", raw)
    working = text != raw
    if agent == "codex":                        # "subject | folder", or the folder alone
        return (text.rsplit(" | ", 1)[0] if " | " in text else ""), working
    text = _IDLE.sub("", text)
    return ("" if text == "Claude Code" else text), working


def by_folder(units: list[tuple], opener_of) -> list[tuple]:
    """The agents' list: (folder, [(session, depth)]) for every folder with
    a session in it. *units* are (folder, sessions), already nested; depth
    counts the openers that are listed too."""
    out = []
    for key, sessions in units:
        depth: dict = {}
        for s in sessions:
            depth[s] = depth.get(opener_of(s), -1) + 1
        if sessions:
            out.append((key, list(depth.items())))
    return out


# --- opening it again --------------------------------------------------------

def resume_command(agent: str, sid: str, cwd: str) -> str:
    """The shell line that opens a finished session in the agent's own
    screen. Without the "ask nothing" switches of the panel's buttons: the
    session may have been started read-only."""
    there = os.path.isdir(cwd)          # often a scratch folder, gone by now
    if agent == "codex":
        # Named folder and no update check: both stop at a question first.
        folder = ["-C", cwd] if there else []
        return shlex.join(["codex", "resume", "-c", "check_for_update_on_startup=false", *folder, sid])
    line = shlex.join(["claude", "--resume", sid] if agent == "claude" else ["opencode", "--session", sid])
    return f"cd {shlex.quote(cwd)} && {line}" if there else line


# --- reading a record ---------------------------------------------------------
# Every reader gives (kind, text): "user" the task, "agent" the answer,
# "tool" a command it ran.

def steps_of(agent: str, line: str) -> list[tuple[str, str]]:
    """One line of a Codex or Claude Code record."""
    try:
        d = json.loads(line)
        return _codex_steps(d) if agent == "codex" else _claude_steps(d)
    except (ValueError, KeyError, TypeError, AttributeError):
        return []


def _codex_steps(d: dict) -> list[tuple[str, str]]:
    p = d.get("payload") or {}
    if d.get("type") != "event_msg" or p.get("type") != "item_completed":
        return []
    item = p["item"]
    kind = item["type"]
    if kind in ("UserMessage", "AgentMessage"):
        text = "\n".join(c["text"] for c in item["content"] if c.get("text"))
        return [("user" if kind == "UserMessage" else "agent", text)] if text else []
    if kind == "CommandExecution":
        cmd = item["command"]
        # ["/bin/bash", "-lc", "<what it ran>"]
        return [("tool", cmd if isinstance(cmd, str) else cmd[-1])]
    if kind == "FileChange":
        changes = item.get("changes") or {}
        return [("tool", "\n".join(changes if isinstance(changes, dict) else
                                   [str(c.get("path", "")) for c in changes]))]
    return []


def _claude_steps(d: dict) -> list[tuple[str, str]]:
    if d.get("type") not in ("user", "assistant") or d.get("isMeta") or d.get("isSidechain"):
        return []
    kind = "user" if d["type"] == "user" else "agent"
    content = d["message"]["content"]
    if isinstance(content, str):
        return [(kind, content)]
    out = []
    for block in content:
        if block.get("type") == "text":
            out.append((kind, block["text"]))
        elif block.get("type") == "tool_use":
            out.append(("tool", _tool(block["name"], block.get("input"))))
    return out


def _tool(name: str, given) -> str:
    given = given if isinstance(given, dict) else {}
    what = next((given[k] for k in ("command", "file_path", "filePath", "path", "pattern", "description")
                 if isinstance(given.get(k), str)), "")
    return what if "command" in given else f"{name} {what}".strip()


def opencode_steps(db: str, sid: str) -> list[tuple[str, str]]:
    """The finished steps of an OpenCode session so far, oldest first."""
    con = _read_db(db)
    try:
        parts: dict[str, list[dict]] = {}
        for mid, data in con.execute("SELECT message_id, data FROM session_part WHERE session_id = ? "
                                     "ORDER BY ordinal", (sid,)):
            parts.setdefault(mid, []).append(json.loads(data))
        out = []
        for mid, kind, raw in con.execute("SELECT id, type, data FROM session_message "
                                          "WHERE session_id = ? ORDER BY seq", (sid,)):
            data = json.loads(raw)
            if kind == "user":
                out.append(("user", data.get("text") or ""))
            elif kind == "assistant":
                if not (data.get("time") or {}).get("completed"):
                    break       # still being written; it comes whole later
                for part in parts.get(mid, ()):
                    if part.get("type") == "text":
                        out.append(("agent", part["text"]))
                    elif part.get("type") == "tool":
                        out.append(("tool", _tool(part["name"], (part.get("state") or {}).get("input"))))
        return out
    finally:
        con.close()
