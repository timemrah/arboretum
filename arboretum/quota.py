"""How much of each coding agent's plan is used (D113, D116).

Each agent is asked through its own command, which answers from its account
without a model call: no tokens are spent, and Arboretum never sees a
credential. Free of GTK; the parsers are pure.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from arboretum import __version__, system

AGENTS = ("claude", "codex", "opencode")
SESSION, WEEK, MONTH = "session", "week", "month"
TIMEOUT = 45


class QuotaError(Exception):
    """The agent did not answer; an earlier reading may still be shown."""


@dataclass(frozen=True)
class Meter:
    window: str                 # SESSION (5 hours), WEEK or MONTH
    used: float                 # percent, 0-100
    resets_at: float | None     # Unix seconds

    @property
    def percent(self) -> int:
        """`used` as shown: whole, and never past a full bar."""
        return round(min(100.0, max(0.0, self.used)))


@dataclass(frozen=True)
class Quota:
    agent: str
    installed: bool = True
    # Empty: signed out, or paying per use, where no plan limit exists.
    meters: list[Meter] = field(default_factory=list)


# --- reading the answers ----------------------------------------------------

_CLAUDE_LINE = re.compile(r"^Current (session|week \(all models\)):\s*([\d.]+)% used(.*)$", re.M)
_CLAUDE_RESET = re.compile(
    r"resets (?:([A-Z][a-z]{2}) (\d{1,2}),? (?:at )?)?(\d{1,2})(?::(\d{2}))?(am|pm)(?: \(([^)]+)\))?")
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def _claude_reset(text: str, now: datetime) -> float | None:
    """"resets Dec 22, 1:40pm (Europe/Istanbul)" as Unix seconds. The year,
    and near the reset also the day, are left out: the next such time."""
    m = _CLAUDE_RESET.search(text)
    if not m:
        return None
    month, day, hour, minute, half, zone = m.groups()
    try:
        here = now.astimezone(ZoneInfo(zone)) if zone else now.astimezone()
        at = here.replace(hour=int(hour) % 12 + (12 if half == "pm" else 0),
                          minute=int(minute or 0), second=0, microsecond=0)
        if month:
            at = at.replace(month=_MONTHS.index(month) + 1, day=int(day))
            if at < here - timedelta(days=180):
                at = at.replace(year=at.year + 1)
        elif at < here:
            at += timedelta(days=1)
    except (ValueError, KeyError, OSError):     # unknown zone or month
        return None
    return at.timestamp()


def parse_claude(out: str, now: datetime) -> list[Meter]:
    """`claude -p /usage --output-format json`: the numbers come as text."""
    text = json.loads(out)["result"]
    return [Meter(SESSION if name == "session" else WEEK, float(used), _claude_reset(rest, now))
            for name, used, rest in _CLAUDE_LINE.findall(text)]


def parse_codex(result: dict) -> list[Meter]:
    """The answer to the app server's account/rateLimits/read."""
    limits = result.get("rateLimits") or {}
    out = []
    for key in ("primary", "secondary"):
        w = limits.get(key)
        if not w:
            continue
        minutes = w.get("windowDurationMins") or (300 if key == "primary" else 10080)
        window = SESSION if minutes < 24 * 60 else WEEK if minutes <= 7 * 24 * 60 else MONTH
        out.append(Meter(window, float(w["usedPercent"]), w.get("resetsAt")))
    return out


def parse_opencode(out: str) -> list[Meter]:
    """OpenCode's usage/limits; "go" is there only with a Go plan."""
    go = (json.loads(out).get("data") or {}).get("go") or {}
    return [Meter(window, float(go[key]["percent"]), go[key]["resetsAt"] / 1000)
            for key, window in (("rolling", SESSION), ("weekly", WEEK), ("monthly", MONTH)) if go.get(key)]


# --- asking -----------------------------------------------------------------

def _search_path(home: Path | None = None) -> str:
    """Where agents install themselves, then PATH: started from the desktop,
    the app lacks what the user's shell puts first (node version managers)."""
    home = home or Path.home()

    def version(p: Path) -> list[int]:
        return [int(n) for n in re.findall(r"\d+", p.parent.name)]
    node = sorted((home / ".nvm/versions/node").glob("*/bin"), key=version, reverse=True)
    extra = [home / ".local/bin", home / ".opencode/bin", *node]
    return os.pathsep.join([*map(str, extra), os.environ.get("PATH", os.defpath)])


# OpenCode's desktop client is also called opencode and opens a window
# whatever it is asked; its package brings the real command along.
_DESKTOP_OPENCODE = Path("/usr/share/opencode")


def _find(agent: str, path: str) -> str | None:
    exe = shutil.which(agent, path=path)
    if exe and agent == "opencode" and Path(exe).parent in (Path("/usr/bin"), Path("/bin")) \
            and _DESKTOP_OPENCODE.is_dir():
        return shutil.which(str(_DESKTOP_OPENCODE / "opencode-cli"))
    return exe


def _env(path: str) -> dict[str, str]:
    return {**os.environ, "PATH": path}     # codex is a node script: node must be found too


def _run(argv: list[str], path: str) -> str:
    # In the home folder, so no project's settings or hooks take part.
    try:
        proc = subprocess.Popen(argv, cwd=Path.home(), env=_env(path), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                encoding="utf-8", errors="replace", **system.child_kwargs())
    except OSError as exc:
        raise QuotaError(type(exc).__name__) from exc
    with proc:
        try:
            out, _err = proc.communicate(timeout=TIMEOUT)
        except subprocess.TimeoutExpired as exc:
            system.stop_tree(proc, hard=True)       # with whatever it started
            raise QuotaError("timed out") from exc
    if proc.returncode:
        raise QuotaError(f"exit code {proc.returncode}")
    return out


def _ask_claude(exe: str, path: str) -> list[Meter]:
    # No settings and no MCP servers: hooks and plugins must not run for this.
    out = _run([exe, "-p", "/usage", "--output-format", "json", "--no-session-persistence",
                "--setting-sources", "", "--strict-mcp-config"], path)
    return parse_claude(out, datetime.now().astimezone())


def _ask_opencode(exe: str, path: str) -> list[Meter]:
    # A private server that ends with the call: the user's own is left alone.
    return parse_opencode(_run([exe, "api", "--standalone", "GET",
                                "/api/experimental/usage/limits"], path))


def _ask_codex(exe: str, path: str) -> list[Meter]:
    """JSON-RPC over stdio, one message per line."""
    try:
        proc = subprocess.Popen([exe, "app-server"], cwd=Path.home(), env=_env(path),
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                errors="replace", **system.child_kwargs())
    except OSError as exc:
        raise QuotaError(type(exc).__name__) from exc
    timer = threading.Timer(TIMEOUT, system.stop_tree, (proc, True))
    timer.start()
    try:
        for msg in ({"id": 1, "method": "initialize", "params": {
                        "clientInfo": {"name": "arboretum", "version": __version__}}},
                    {"method": "initialized"},
                    {"id": 2, "method": "account/rateLimits/read"}):
            proc.stdin.write(json.dumps(msg) + "\n")
        proc.stdin.flush()
        for line in proc.stdout:
            answer = json.loads(line)
            if answer.get("id") != 2:
                continue
            if "error" in answer:
                if "authentication required" in str(answer["error"].get("message", "")):
                    return []
                raise QuotaError("codex refused")
            return parse_codex(answer["result"])
        raise QuotaError("codex gave no answer")
    except OSError as exc:
        raise QuotaError(type(exc).__name__) from exc
    finally:
        timer.cancel()
        system.stop_tree(proc)
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            system.stop_tree(proc, hard=True)
            proc.wait()
        for pipe in (proc.stdin, proc.stdout):
            try:
                pipe.close()
            except OSError:         # unsent input to a server that is gone
                pass


_ASK: dict[str, Callable[[str, str], list[Meter]]] = {
    "claude": _ask_claude, "codex": _ask_codex, "opencode": _ask_opencode}


def read(agent: str) -> Quota:
    """How much of *agent*'s plan is used now. Takes seconds: off the UI thread.
    Raises QuotaError when it cannot be told."""
    path = _search_path()
    exe = _find(agent, path)
    if exe is None:
        return Quota(agent, installed=False)
    try:
        return Quota(agent, meters=_ASK[agent](exe, path))
    except (ValueError, KeyError, TypeError, AttributeError) as exc:    # another version's format
        raise QuotaError(f"unexpected answer from {agent}") from exc
