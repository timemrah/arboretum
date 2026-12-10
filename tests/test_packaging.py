"""The .deb build script (tools/build-deb.py) and the data files it ships."""

import importlib.util
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
APP_ID = "io.github.timemrah.Arboretum"


def _load():
    spec = importlib.util.spec_from_file_location("build_deb", REPO / "tools" / "build-deb.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


build_deb = _load()


@pytest.mark.parametrize("pep440, deb", [
    ("0.1.0", "0.1.0"),
    ("0.1.0.dev0", "0.1.0~dev0"),
    ("0.2.0rc1", "0.2.0~rc1"),
    ("1.0.0b2", "1.0.0~b2"),
])
def test_deb_version_sorts_prereleases_first(pep440, deb):
    assert build_deb.deb_version(pep440) == deb


def test_metainfo_lists_the_release_being_built():
    # A release build must have its own <release> entry (software centres show it).
    version = build_deb.upstream_version()
    if re.search(r"(dev|a|b|rc)\d*$", version):
        pytest.skip("pre-release")
    root = ET.parse(REPO / "data" / f"{APP_ID}.metainfo.xml").getroot()
    assert version in [r.get("version") for r in root.iter("release")]


def test_desktop_file_opens_tree_files():
    text = (REPO / "data" / f"{APP_ID}.desktop").read_text(encoding="utf-8")
    assert "MimeType=application/x-arboretum;" in text
    assert re.search(r"^Exec=arboretum %f$", text, re.M)
    mime = ET.parse(REPO / "data" / f"{APP_ID}.mime.xml").getroot()
    ns = "{http://www.freedesktop.org/standards/shared-mime-info}"
    globs = [g.get("pattern") for g in mime.iter(f"{ns}glob")]
    assert globs == ["*.arboretum"]


@pytest.mark.skipif(shutil.which("dpkg-deb") is None, reason="needs dpkg-deb")
def test_staged_tree_has_code_launcher_and_desktop_integration(tmp_path):
    root = tmp_path / "root"
    build_deb.stage(root, "0.1.0")
    build_deb.control(root, "0.1.0")
    for rel in ["usr/bin/arboretum", "usr/lib/arboretum/arboretum/cli.py",
                "usr/lib/arboretum/arboretum/gui/icons/hicolor/scalable/actions/arboretum-repo-symbolic.svg",
                f"usr/share/applications/{APP_ID}.desktop", f"usr/share/metainfo/{APP_ID}.metainfo.xml",
                f"usr/share/mime/packages/{APP_ID}.xml",
                f"usr/share/icons/hicolor/scalable/apps/{APP_ID}.svg",
                "usr/share/locale/tr/LC_MESSAGES/arboretum.mo", "usr/share/doc/arboretum/copyright",
                "usr/share/man/man1/arboretum.1.gz",
                "DEBIAN/control", "DEBIAN/md5sums"]:
        assert (root / rel).is_file(), rel
    assert not list(root.rglob("__pycache__"))
    control = (root / "DEBIAN" / "control").read_text()
    assert "Version: 0.1.0\n" in control and "Architecture: all\n" in control
    # The launcher finds the shipped code, not a checkout or a user's site-packages.
    launcher = (root / "usr/bin/arboretum").read_text()
    assert launcher.startswith("#!/usr/bin/python3 -I\n") and '"/usr/lib/arboretum"' in launcher
    out = tmp_path / "a.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(root), str(out)], check=True,
                   stdout=subprocess.DEVNULL)
    listing = subprocess.run(["dpkg-deb", "-c", str(out)], check=True, capture_output=True, text=True).stdout
    assert "root/root" in listing
