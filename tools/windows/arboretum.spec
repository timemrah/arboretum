# PyInstaller recipe of the Windows app (D89); run by tools/windows/build.py
# inside MSYS2 UCRT64, whose Python, PyGObject, GTK4 and libadwaita it bundles.
# -*- mode: python -*-
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

REPO = Path(SPECPATH).resolve().parents[1]
BUILD = REPO / "build" / "windows"
APP_ID = "io.github.timemrah.Arboretum"

a = Analysis(
    [str(REPO / "tools" / "windows" / "launch.py")],
    pathex=[str(REPO)],
    datas=[
        (str(REPO / "arboretum" / "gui" / "icons"), "arboretum/gui/icons"),
        # The app icon, where the GUI's own icon search path finds it.
        (str(REPO / "data" / "icons" / f"{APP_ID}.svg"), "arboretum/gui/icons/hicolor/scalable/apps"),
        # Our translations beside GTK's; gui/i18n.py looks in share/locale.
        (str(REPO / "build" / "locale"), "share/locale"),
    ],
    hiddenimports=[
        *collect_submodules("arboretum"),
        "gi.repository.Adw", "gi.repository.Gtk", "gi.repository.Gdk", "gi.repository.GdkPixbuf",
        "gi.repository.Gio", "gi.repository.GLib", "gi.repository.GObject",
        "gi.repository.Graphene", "gi.repository.Pango",
    ],
    hooksconfig={
        "gi": {
            "module-versions": {"Gtk": "4.0", "Gdk": "4.0"},
            "icons": ["Adwaita", "hicolor"],
            "themes": ["Adwaita"],
            "languages": ["tr"],
        },
    },
    excludes=["tkinter", "unittest", "pydoc", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Arboretum",
    console=False,
    icon=str(BUILD / "arboretum.ico"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="Arboretum")
