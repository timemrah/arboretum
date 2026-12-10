"""Build the Windows installer (D89). Runs in MSYS2 UCRT64 with Python,
PyGObject, GTK4, libadwaita, librsvg, Pillow and NSIS installed, and
PyInstaller in a venv (a build tool only; nothing is pip-installed for
users). GitHub Actions runs it; see .github/workflows/build.yml.
  python tools/windows/build.py            # build/windows/dist/Arboretum + dist/Arboretum-<v>-Setup.exe
  python tools/windows/build.py --print    # only print the installer's file name
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BUILD = REPO / "build" / "windows"
APP_ID = "io.github.timemrah.Arboretum"


def version() -> str:
    text = (REPO / "arboretum" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'^__version__ = "([^"]+)"', text, re.M).group(1)


def installer() -> Path:
    return REPO / "dist" / f"Arboretum-{version()}-Setup.exe"


def icon() -> Path:
    """The .exe and installer icon, drawn from the app's SVG."""
    from PIL import Image

    png, ico = BUILD / "arboretum-256.png", BUILD / "arboretum.ico"
    subprocess.run(["rsvg-convert", "-w", "256", "-h", "256", "-o", str(png),
                    str(REPO / "data" / "icons" / f"{APP_ID}.svg")], check=True)
    Image.open(png).save(ico, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    return ico


def main(argv: list[str]) -> int:
    if "--print" in argv:
        print(installer())
        return 0
    BUILD.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, str(REPO / "tools" / "i18n.py"), "compile"], check=True)
    ico = icon()
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    "--distpath", str(BUILD / "dist"), "--workpath", str(BUILD / "work"),
                    str(REPO / "tools" / "windows" / "arboretum.spec")], check=True)
    app = BUILD / "dist" / "Arboretum"
    if not (app / "Arboretum.exe").is_file():
        raise SystemExit("PyInstaller made no Arboretum.exe")
    out = installer()
    out.parent.mkdir(exist_ok=True)
    makensis = shutil.which("makensis") or "makensis"
    subprocess.run([makensis, "-V2", f"-DVERSION={version()}", f"-DSRCDIR={app}",
                    f"-DICON={ico}", f"-DOUTFILE={out}",
                    str(REPO / "tools" / "windows" / "installer.nsi")], check=True)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
