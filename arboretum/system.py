"""What differs between Linux, Windows and macOS (D87), in one place.

Core modules ask this module instead of testing sys.platform themselves, so
each difference is decided once and tests can patch it. Standard library
only; nothing here imports GTK.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"

APP_NAME = "Arboretum"


def config_dir() -> Path:
    """Settings and the active tree. XDG_CONFIG_HOME wins on every platform:
    tests and dogfooding point it at a scratch folder."""
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "arboretum"
    if IS_WINDOWS:
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / APP_NAME
    if IS_MACOS:
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return Path.home() / ".config" / "arboretum"


def state_dir() -> Path:
    """Window sizes, caches, logs: this machine only, never roamed."""
    xdg = os.environ.get("XDG_STATE_HOME")
    if xdg:
        return Path(xdg) / "arboretum"
    if IS_WINDOWS:
        # Local, not Roaming: a domain profile must not carry it to other PCs.
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / APP_NAME
    if IS_MACOS:
        return Path.home() / "Library" / "Application Support" / APP_NAME / "State"
    return Path.home() / ".local" / "state" / "arboretum"


# --- child processes -------------------------------------------------------

def child_kwargs() -> dict:
    """Popen arguments for a child the app may have to stop with its helpers
    (git starts ssh and remote helpers). On Windows also no console window:
    the GUI build has none, and each git call would flash one."""
    if IS_WINDOWS:
        return {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def quiet_kwargs() -> dict:
    """Popen arguments for a short child that is waited for: only the
    console window matters."""
    if IS_WINDOWS:
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def stop_tree(proc: subprocess.Popen, hard: bool = False) -> None:
    """End *proc* and the processes it started. Windows has no process-group
    signal for a windowless child, so the tree is ended by taskkill."""
    if proc.poll() is not None:
        return
    if IS_WINDOWS:
        try:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=30, **quiet_kwargs())
        except (OSError, subprocess.TimeoutExpired):
            pass
        if proc.poll() is None:
            proc.kill()
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL if hard else signal.SIGTERM)
    except ProcessLookupError:
        pass


# --- one app at a time ----------------------------------------------------

_instance_handle = None


def single_instance(app_id: str, window_title: str) -> bool:
    """True if this process may run the app. On Linux GApplication makes the
    app unique over D-Bus; Windows has no session bus, so two launches would
    run two apps syncing the same repos at once. There a named mutex says
    one is running already: its window is brought forward and this launch
    ends. A tree file double-clicked meanwhile is not passed on (yet)."""
    global _instance_handle
    if not IS_WINDOWS:
        return True
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateMutexW.restype = wintypes.HANDLE
    handle = kernel.CreateMutexW(None, False, f"Local\\{app_id}")
    if not handle:
        return True                 # cannot tell; running twice beats not running
    if ctypes.get_last_error() != 183:  # ERROR_ALREADY_EXISTS
        _instance_handle = handle   # held for the life of the process
        return True
    user = ctypes.WinDLL("user32")
    user.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user.FindWindowW.restype = wintypes.HWND
    hwnd = user.FindWindowW(None, window_title)
    if hwnd:
        user.ShowWindow(hwnd, 9)        # SW_RESTORE
        user.SetForegroundWindow(hwnd)
    return False


# --- an outside terminal -------------------------------------------------

def terminal_command(path: str, which=None) -> tuple[list[str], bool]:
    """How to open a terminal in *path* outside the app, where there is no
    VTE panel (Windows, D88): Windows Terminal if installed, else
    PowerShell, else cmd. Returns (argv, needs a new console); the folder
    is passed as cwd except to Windows Terminal, which takes it as -d.
    *which* is shutil.which, replaceable in tests."""
    import shutil
    which = which or shutil.which
    if IS_MACOS:
        return ["open", "-a", "Terminal", path], False
    if which("wt"):
        # wt reads ";" as its own command separator.
        return [which("wt"), "-d", path.replace(";", "\\;")], False
    for shell in ("powershell", "cmd"):
        if which(shell):
            return [which(shell), *(["-NoExit"] if shell == "powershell" else [])], True
    raise OSError("no terminal found")


def open_terminal(path: str) -> None:
    argv, console = terminal_command(path)
    flags = subprocess.CREATE_NEW_CONSOLE if IS_WINDOWS and console else 0
    subprocess.Popen(argv, cwd=path, stdin=subprocess.DEVNULL, creationflags=flags,
                     close_fds=True)


def process_command(pid: int) -> tuple[str, list[str]] | None:
    """The short name and argv of process *pid*, or None where it cannot be
    read: names the program running in a terminal tab (D109). Linux reads
    /proc; the VTE panel exists nowhere else."""
    if IS_WINDOWS or IS_MACOS:
        return None
    try:
        with open(f"/proc/{pid}/comm", "rb") as f:
            comm = f.read().decode(errors="replace").strip()
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            argv = [a.decode(errors="replace") for a in f.read().split(b"\0") if a]
    except OSError:
        return None
    return comm, argv


# --- paths -----------------------------------------------------------------

def is_link(p: Path) -> bool:
    """A symbolic link, or on Windows also a junction (a directory link that
    is_symlink does not report): both could lead a write outside the root."""
    try:
        if p.is_symlink():
            return True
        return IS_WINDOWS and p.is_junction()
    except OSError:
        return False


def same_or_inside(path: str, base: str) -> bool:
    """*path* is *base* or below it; both already resolved. Case-insensitive
    where the file system is (Windows; macOS by default)."""
    if IS_WINDOWS or IS_MACOS:
        path, base = os.path.normcase(path).casefold(), os.path.normcase(base).casefold()
    base = base.rstrip(os.sep) or os.sep
    if path == base:
        return True
    return path.startswith(base if base.endswith(os.sep) else base + os.sep)


def same_path(a: str, b: str) -> bool:
    return same_or_inside(a, b) and same_or_inside(b, a)


def system_dirs() -> list[str]:
    """Folders that can never be the root nor contain it."""
    if IS_WINDOWS:
        win = os.environ.get("SystemRoot") or r"C:\Windows"
        out = [win]
        for var in ("ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
            if os.environ.get(var):
                out.append(os.environ[var])
        return out
    dirs = ["/bin", "/boot", "/dev", "/etc", "/lib", "/lib64", "/proc", "/root", "/run",
            "/sbin", "/sys", "/usr", "/var"]
    if IS_MACOS:
        dirs += ["/System", "/Library", "/Applications", "/private"]
    return dirs


def is_drive_root(real: str) -> bool:
    """/ on POSIX; C:\\ or \\\\server\\share\\ on Windows."""
    return Path(real).parent == Path(real)


# Names Windows will not create, whatever the folder (from the Win32 docs).
_WIN_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                 *(f"LPT{i}" for i in range(1, 10))}
_WIN_BAD_CHARS = set('<>:"\\|?*') | {chr(i) for i in range(32)}


def windows_name_problem(name: str) -> str | None:
    """Why a folder name made on Linux cannot exist on Windows, or None. Pure:
    a tree file is checked against it on every platform (D87)."""
    bad = sorted(set(name) & _WIN_BAD_CHARS)
    if bad:
        return "contains " + " ".join(repr(c) for c in bad)
    if name.endswith((" ", ".")):
        return "ends with a space or a dot"
    if name.split(".")[0].upper().rstrip() in _WIN_RESERVED:
        return "is a reserved name"
    return None
