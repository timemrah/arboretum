"""Exercise the local launcher in a scratch home without a network or desktop."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Debian launcher")


def test_setup_failure_reports_stage_and_preserves_exit_code(tmp_path):
    repo = Path(__file__).resolve().parents[1]
    for name in ("setup.sh", "tools/i18n.py", "po/tr.po", "arboretum/gui/i18n.py",
                 "arboretum/gui/setup_error.py"):
        dest = tmp_path / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(repo / name, dest)
    tools = tmp_path / "bin"
    tools.mkdir()
    for name, command in {
        "zenity": 'echo "$@" >> "$HOME/dialog"; exit 1',
        "dpkg-query": "exit 1",
        "apt-get": "exit 1",
        "python3": """case "$2" in
            *GtkSource*) exit 1 ;;
            *ctypes*) exit 1 ;;
            *) exec /usr/bin/python3 "$@" ;;
        esac""",
    }.items():
        script = tools / name
        script.write_text("#!/bin/sh\n" + command + "\n")
        script.chmod(0o755)
    env = dict(HOME=str(tmp_path), PATH=f"{tools}:/usr/bin", DISPLAY=":999", LANGUAGE="tr", LANG="C.UTF-8")
    run = subprocess.run(["sh", "setup.sh"], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert run.returncode == 1
    assert "failed during dependencies" in run.stderr
    dialog = tmp_path / "dialog"
    assert "Eksik paketler" in dialog.read_text()
    assert "gir1.2-gtksource-5" in dialog.read_text()
    assert "Installed:" not in run.stdout

    (tools / "python3").write_text("#!/bin/sh\nexit 17\n")
    run = subprocess.run(["sh", "setup.sh"], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert run.returncode == 17
    assert "failed during translations" in run.stderr
    assert "failed during translations" in dialog.read_text()
