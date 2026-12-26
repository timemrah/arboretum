"""Exercise the local launcher in a scratch home without a network or desktop."""

import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Debian launcher")

REPO = Path(__file__).resolve().parents[1]


def packages(name: str) -> list[str]:
    text = (REPO / "setup.sh").read_text()
    return text.split(f'\n{name}="', 1)[1].split('"', 1)[0].split()


@pytest.fixture
def scratch(tmp_path):
    """A copy of the checkout with fake package tools: nothing here may reach
    the real pkexec, sudo or apt."""
    for name in ("setup.sh", "tools/i18n.py", "po/tr.po", "arboretum", "data"):
        source, dest = REPO / name, tmp_path / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, dest, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy(source, dest)
    (tmp_path / "bin").mkdir()
    for name, command in {
        "zenity": 'echo "$@" >> "$HOME/dialog"',
        "id": "echo 1000",
        "pkexec": 'echo pkexec >> "$HOME/root"; exec "$@"',
        "sudo": 'echo sudo >> "$HOME/root"; exec "$@"',
        "dpkg-query": 'for p; do :; done; grep -qx -- "$p" "$HOME/installed" && printf installed',
        "apt-get": """echo "$@" >> "$HOME/apt"
            [ "$1" = update ] && exit 0
            shift 3
            printf '%s\\n' "$@" >> "$HOME/installed" """,
    }.items():
        fake(tmp_path, name, command)
    return tmp_path


def fake(home: Path, name: str, command: str) -> None:
    script = home / "bin" / name
    script.write_text("#!/bin/sh\n" + command + "\n")
    script.chmod(0o755)


def install(home: Path, present: list[str], **env) -> subprocess.CompletedProcess:
    (home / "installed").write_text("".join(p + "\n" for p in present))
    env = {"HOME": str(home), "PATH": f"{home / 'bin'}:/usr/bin", "DISPLAY": ":999",
           "LANGUAGE": "tr", "LANG": "C.UTF-8", **env}
    return subprocess.run(["sh", "setup.sh"], cwd=home, env=env, capture_output=True, text=True)


def test_setup_installs_the_packages_of_the_deb():
    deb = runpy.run_path(str(REPO / "tools/build-deb.py"))
    assert packages("REQUIRED") == [entry.split()[0] for entry in deb["DEPENDS"]]
    assert packages("RECOMMENDED") == deb["RECOMMENDS"]


def test_only_missing_packages_are_installed_with_one_password(scratch):
    missing = ["gir1.2-vte-3.91", "wl-clipboard"]
    present = [p for p in packages("REQUIRED") + packages("RECOMMENDED") if p not in missing]
    run = install(scratch, present)
    assert run.returncode == 0, run.stderr
    assert (scratch / "root").read_text() == "pkexec\n"
    assert (scratch / "apt").read_text().splitlines() == [
        "update",
        "install -y --no-remove gir1.2-vte-3.91",
        "install -y --no-remove wl-clipboard",
    ]
    assert "Installed:" in run.stdout


def test_nothing_missing_asks_for_no_password(scratch):
    run = install(scratch, packages("REQUIRED") + packages("RECOMMENDED"))
    assert run.returncode == 0, run.stderr
    assert not (scratch / "root").exists()


def test_without_a_desktop_sudo_asks(scratch):
    run = install(scratch, [], DISPLAY="")
    assert run.returncode == 0, run.stderr
    assert (scratch / "root").read_text() == "sudo\n"


def test_refused_password_reports_stage_and_missing_packages(scratch):
    fake(scratch, "pkexec", "exit 126")
    run = install(scratch, [])
    assert run.returncode == 1
    assert "failed during dependencies" in run.stderr
    assert "sudo apt install python3" in run.stderr
    dialog = (scratch / "dialog").read_text()
    assert "Eksik paketler" in dialog
    assert "gir1.2-gtksource-5" in dialog
    assert "Installed:" not in run.stdout


def test_later_failure_preserves_stage_and_exit_code(scratch):
    fake(scratch, "python3", "exit 17")
    run = install(scratch, packages("REQUIRED") + packages("RECOMMENDED"))
    assert run.returncode == 17
    assert "failed during translations" in run.stderr
    assert "failed during translations" in (scratch / "dialog").read_text()
