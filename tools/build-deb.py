"""Build dist/arboretum_<version>_all.deb from the checkout (D17).

A staged tree packed with `dpkg-deb --build`: no debhelper, no build
dependencies beyond dpkg-deb and gzip. Run from any directory:
  python3 tools/build-deb.py            # build
  python3 tools/build-deb.py --print    # only print the file name it would build
"""

from __future__ import annotations

import gzip
import hashlib
import os
import re
import shutil
import subprocess
import sys
from email.utils import format_datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
APP_ID = "io.github.timemrah.Arboretum"
PKG = "arboretum"
LIB = "usr/lib/arboretum"
# A GitHub noreply address: the package needs a maintainer address, and the
# maintainer's own mail stays private (the repo is public).
MAINTAINER = "timemrah <timemrah@users.noreply.github.com>"

DEPENDS = [
    "python3 (>= 3.13)",
    "python3-gi",
    "gir1.2-gtk-4.0",
    "gir1.2-gtksource-5",
    "gir1.2-webkit-6.0",
    "gir1.2-adw-1",
    "gir1.2-secret-1",
    "gir1.2-vte-3.91",
    "libmd4c-html0",
    "git",
]
# wl-clipboard: programs in the terminal panel (Claude Code, for one) copy
# with wl-copy; VTE ignores the OSC 52 they fall back to (D91).
RECOMMENDS = [
    "gnome-shell-extension-appindicator", "wl-clipboard",
    "libgtk-4-media-gstreamer", "gstreamer1.0-plugins-good", "gstreamer1.0-libav", "webp-pixbuf-loader",
]

DESCRIPTION = """\
Carry a folder tree of git repositories between computers
 Arboretum keeps a projects folder the same on every computer: the folders,
 which git repository sits where, and whether each one is downloaded and kept
 in sync. The tree is exported to a file and opened on another computer,
 where the folders and repository links are set up at once.
 .
 Nothing is deleted automatically and local work is never discarded:
 conflicts are reported, not resolved."""

LAUNCHER = f"""\
#!/usr/bin/python3 -I
# Arboretum launcher (Debian package): the code lives in /{LIB}.
import sys

sys.path.insert(0, "/{LIB}")
from arboretum.cli import main  # noqa: E402

sys.exit(main())
"""

# Byte-compile at install time and clean up at removal, as py3compile and
# py3clean would; root running the app could otherwise leave stray caches.
POSTINST = f"""\
#!/bin/sh
set -e
if [ "$1" = configure ] && command -v python3 >/dev/null 2>&1; then
    python3 -m compileall -q -j0 /{LIB} >/dev/null || true
fi
"""
PRERM = f"""\
#!/bin/sh
set -e
find /{LIB} -name __pycache__ -type d -prune -exec rm -rf {{}} + 2>/dev/null || true
"""

COPYRIGHT = """\
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: Arboretum
Source: https://github.com/timemrah/arboretum

Files: *
Copyright: 2026 timemrah
License: GPL-3.0-or-later

License: GPL-3.0-or-later
 This program is free software: you can redistribute it and/or modify it
 under the terms of the GNU General Public License as published by the Free
 Software Foundation, either version 3 of the License, or (at your option)
 any later version.
 .
 On Debian systems, the complete text of the GNU General Public License
 version 3 can be found in "/usr/share/common-licenses/GPL-3".
"""


def upstream_version() -> str:
    text = (REPO / "arboretum" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'^__version__ = "([^"]+)"', text, re.M)
    if not m:
        raise SystemExit("no __version__ in arboretum/__init__.py")
    return m.group(1)


def deb_version(v: str) -> str:
    """PEP 440 to Debian: a pre-release sorts before the release (0.1.0~dev0 < 0.1.0)."""
    return re.sub(r"\.?(dev|a|b|rc)(\d*)$", r"~\1\2", v)


def changelog(version: str) -> bytes:
    when = format_datetime(_build_time())
    text = (f"{PKG} ({version}) unstable; urgency=medium\n\n"
            f"  * Release {version}; see https://github.com/timemrah/arboretum/releases\n\n"
            f" -- {MAINTAINER}  {when}\n")
    return gzip.compress(text.encode(), mtime=0, compresslevel=9)


def manpage(version: str) -> bytes:
    """arboretum(1), from the CLI's own argparse help so the two never drift."""
    sys.path.insert(0, str(REPO))
    from arboretum.cli import build_parser

    ap = build_parser()
    sub = next(a for a in ap._actions if a.__class__.__name__ == "_SubParsersAction")

    def esc(t: str) -> str:
        return t.replace("\\", "\\\\").replace("-", "\\-")

    lines = [
        f'.TH ARBORETUM 1 "{_build_time():%Y-%m-%d}" "arboretum {version}" "User Commands"',
        ".SH NAME", "arboretum \\- " + esc(ap.description.rstrip(".").lower()),
        ".SH SYNOPSIS", ".B arboretum", ".RI [ tree-file ]", ".br",
        ".B arboretum", ".I command", ".RI [ options ]",
        ".SH DESCRIPTION",
        "Without arguments, or with a tree file, arboretum opens the app window.",
        "With a command it works in the terminal; exit status is 0 on success,",
        "1 on an error and 3 when something needs attention.",
        ".SH COMMANDS",
    ]
    for choice in sub._choices_actions:
        lines += [".TP", f".B {esc(choice.dest)}", esc(choice.help)]
    lines += [
        ".PP", "Each command has its own help:", ".B arboretum", ".I command", ".B \\-\\-help",
        ".SH SEE ALSO", "https://github.com/timemrah/arboretum", "",
    ]
    return gzip.compress("\n".join(lines).encode(), mtime=0, compresslevel=9)


def _build_time():
    from datetime import UTC, datetime
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    return datetime.fromtimestamp(int(epoch), UTC) if epoch else datetime.now(UTC)


def _write(path: Path, data: str | bytes, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode()
    path.write_bytes(data)
    path.chmod(mode)


def _copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    dst.chmod(0o644)


def stage(root: Path, version: str) -> None:
    # Code: the package only, no caches.
    for src in sorted((REPO / "arboretum").rglob("*")):
        if "__pycache__" in src.parts or src.suffix == ".pyc" or not src.is_file():
            continue
        if src.name == "license" and src.parent.name == "github-markdown-css":
            continue  # included in the package copyright below
        _copy(src, root / LIB / src.relative_to(REPO))
    _write(root / "usr/bin" / PKG, LAUNCHER, 0o755)
    _write(root / "usr/share/man/man1" / f"{PKG}.1.gz", manpage(version))

    data = REPO / "data"
    _copy(data / f"{APP_ID}.desktop", root / f"usr/share/applications/{APP_ID}.desktop")
    _copy(data / f"{APP_ID}.metainfo.xml", root / f"usr/share/metainfo/{APP_ID}.metainfo.xml")
    _copy(data / f"{APP_ID}.mime.xml", root / f"usr/share/mime/packages/{APP_ID}.xml")
    _copy(data / "icons" / f"{APP_ID}.svg", root / f"usr/share/icons/hicolor/scalable/apps/{APP_ID}.svg")

    subprocess.run([sys.executable, str(REPO / "tools" / "i18n.py"), "compile"], check=True,
                   stdout=subprocess.DEVNULL)
    for mo in sorted((REPO / "build" / "locale").glob("*/LC_MESSAGES/*.mo")):
        _copy(mo, root / "usr/share/locale" / mo.relative_to(REPO / "build" / "locale"))

    doc = root / "usr/share/doc" / PKG
    license_text = (REPO / "arboretum/gui/github-markdown-css/license").read_text().splitlines()
    css_notice = "\nFiles: arboretum/gui/github-markdown-css/*\n"
    css_notice += license_text[2].replace("Copyright (c)", "Copyright:") + "\nLicense: Expat\n"
    css_notice += "".join(" " + (line or ".") + "\n" for line in license_text[4:])
    _write(doc / "copyright", COPYRIGHT + css_notice)
    _write(doc / "changelog.gz", changelog(version))

    for d in [p for p in root.rglob("*") if p.is_dir()] + [root]:
        d.chmod(0o755)


def control(root: Path, version: str) -> None:
    files = sorted(p for p in root.rglob("*") if p.is_file() and "DEBIAN" not in p.relative_to(root).parts)
    size_kb = sum((p.stat().st_size + 1023) // 1024 for p in files)
    meta = root / "DEBIAN"
    _write(meta / "control", (
        f"Package: {PKG}\n"
        f"Version: {version}\n"
        "Architecture: all\n"
        f"Maintainer: {MAINTAINER}\n"
        f"Installed-Size: {size_kb}\n"
        f"Depends: {', '.join(DEPENDS)}\n"
        f"Recommends: {', '.join(RECOMMENDS)}\n"
        "Section: vcs\n"
        "Priority: optional\n"
        "Homepage: https://github.com/timemrah/arboretum\n"
        f"Description: {DESCRIPTION}\n"))
    _write(meta / "md5sums", "".join(
        f"{hashlib.md5(p.read_bytes()).hexdigest()}  {p.relative_to(root)}\n" for p in files))
    _write(meta / "postinst", POSTINST, 0o755)
    _write(meta / "prerm", PRERM, 0o755)
    meta.chmod(0o755)


def main(argv: list[str]) -> int:
    version = deb_version(upstream_version())
    out = REPO / "dist" / f"{PKG}_{version}_all.deb"
    if "--print" in argv:
        print(out)
        return 0
    root = REPO / "build" / "deb" / f"{PKG}_{version}_all"
    shutil.rmtree(root, ignore_errors=True)
    os.umask(0o022)
    stage(root, version)
    control(root, version)
    out.parent.mkdir(exist_ok=True)
    subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "--build", str(root), str(out)],
                   check=True, stdout=subprocess.DEVNULL)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
