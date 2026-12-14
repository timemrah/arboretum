"""Localized setup failure messages. Keep independent of GTK and PyGObject."""

import sys

from arboretum.gui.i18n import _


def message(stage: str, missing: str) -> str:
    if missing:
        return _("Installation stopped. Missing packages: {packages}").format(packages=missing.strip())
    return {
        "dependencies": _("Installation stopped while checking required packages."),
        "translations": _("Installation stopped while preparing translations."),
        "copy": _("Installation stopped while copying the application files."),
        "launcher": _("Installation stopped while creating the application launcher."),
        "remove": _("Arboretum could not be removed completely."),
    }.get(stage, _("Arboretum installation failed."))


if __name__ == "__main__":
    print(message(sys.argv[1], sys.argv[2]))
