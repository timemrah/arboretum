"""Shows a running agent session in a terminal tab as it goes (D119).

Runs inside the panel's VTE, as a program of its own. Codex locks a session
to the process working in it and shows others only a still picture, so
while the agent runs its record is printed here instead. Exits with
CONTINUE when the user wants the finished session in the agent's own screen.
"""

from __future__ import annotations

import os
import select
import sqlite3
import sys

from arboretum import agents
from arboretum.gui.i18n import _

CONTINUE = 10
_EVERY = 0.5        # seconds between looks at the record
_STYLE = {"user": "\x1b[1;36m", "agent": "", "tool": "\x1b[2m"}
_LEAD = {"user": "› ", "agent": "● ", "tool": "$ "}
_TOOL_LINES = 4


def printable(text: str) -> str:
    """Without control characters: a record holds whatever the agent read,
    and an escape sequence in it would drive the terminal."""
    return "".join(c for c in text if c in "\n\t" or (c.isprintable() or c == "\u200d"))


def render(kind: str, text: str) -> str:
    lines = printable(text).strip().split("\n")
    if kind == "tool" and len(lines) > _TOOL_LINES:
        lines = [*lines[:_TOOL_LINES], "…"]
    body = ("\n" + " " * len(_LEAD[kind])).join(lines)
    return f"{_STYLE[kind]}{_LEAD[kind]}{body}\x1b[0m\n\n".replace("\n", "\r\n")


class Record:
    """The steps added to a session's record since the last look."""

    def __init__(self, agent: str, log: str, sid: str):
        self.agent, self.log, self.sid = agent, log, sid
        self.seen = 0           # bytes of the file, or steps of the database
        self.rest = b""

    def new(self) -> list[tuple[str, str]]:
        try:
            if self.agent == "opencode":
                steps = agents.opencode_steps(self.log, self.sid)
                fresh, self.seen = steps[self.seen:], max(self.seen, len(steps))
                return fresh
            with open(self.log, "rb") as f:
                f.seek(self.seen)
                data = f.read()
        except (OSError, ValueError, KeyError, sqlite3.Error):
            return []           # busy or not there yet: the next look has it
        self.seen += len(data)
        *lines, self.rest = (self.rest + data).split(b"\n")
        return [s for line in lines for s in agents.steps_of(self.agent, line.decode("utf-8", "replace"))]


def main(argv: list[str]) -> int:
    import termios  # not on Windows, where the panel only imports CONTINUE
    import tty

    agent, log, sid, pid, name = argv
    record = Record(agent, log, sid)

    def show() -> None:
        for kind, text in record.new():
            if text.strip():
                sys.stdout.write(render(kind, text))
        sys.stdout.flush()

    def say(text: str) -> None:
        sys.stdout.write(f"\x1b[1;33m{text}\x1b[0m\r\n\r\n")
        sys.stdout.flush()

    before = termios.tcgetattr(0)
    tty.setcbreak(0)            # typing here reaches nobody: do not echo it
    try:
        say(_("{agent} is working in the background. You are watching; it cannot be typed to "
              "until it finishes.").format(agent=name))
        try:
            process = os.pidfd_open(int(pid))
        except OSError:
            process = None      # finished meanwhile
        while process is not None:
            show()
            ready, _w, _x = select.select([0, process], [], [], _EVERY)
            if 0 in ready and not os.read(0, 1024):
                return 0
            if process in ready:
                break
        show()
        say(_("{agent} has finished. Press Enter to continue the conversation.").format(agent=name))
        while (key := os.read(0, 1024)):
            if b"\n" in key or b"\r" in key:
                return CONTINUE
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        termios.tcsetattr(0, termios.TCSADRAIN, before)
