#!/bin/sh
# Make the repo checkout runnable as an installed app, for this user only, until
# the .deb exists (M4). No root. The code is copied to a folder of its own and
# the launcher runs that copy: the checkout may be in the middle of an edit
# (the maintainer once opened the app while Claude was changing it, and it
# failed to start). Run this again after a pull or a finished change.
#   ./setup.sh           install or refresh
#   ./setup.sh --remove  take it away (do this once the .deb is in)
set -e
stage=initialization
scratch=""
missing=""

finish_setup() {
    status=$?
    trap - EXIT
    set +e
    if [ -n "$scratch" ]; then rm -rf "$scratch"; fi
    if [ "$status" -ne 0 ]; then
        printf '\nERROR: Arboretum setup failed during %s (exit %s).\n' "$stage" "$status" >&2
        if [ -n "$DISPLAY$WAYLAND_DISPLAY" ]; then
            message=$(cd "$REPO" && python3 -m arboretum.gui.setup_error "$stage" "$missing" 2>/dev/null) ||
                message="Arboretum setup failed during $stage.$missing"
            if command -v zenity >/dev/null 2>&1; then
                zenity --error --no-markup --title=Arboretum --text="$message"
            elif command -v notify-send >/dev/null 2>&1; then
                notify-send -u critical Arboretum "$message"
            fi
        fi
    fi
    exit "$status"
}
trap finish_setup EXIT

REPO="$(cd "$(dirname "$0")" && pwd)"
APP=io.github.timemrah.Arboretum
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
BIN="$HOME/.local/bin/arboretum"
APPDIR="$DATA/arboretum/app"
DESKTOP="$DATA/applications/$APP.desktop"
ICON="$DATA/icons/hicolor/scalable/apps/$APP.svg"

refresh_caches() {
    update-desktop-database -q "$DATA/applications" 2>/dev/null || true
    gtk-update-icon-cache -q -t "$DATA/icons/hicolor" 2>/dev/null || true
}

if [ "$1" = "--remove" ]; then
    stage=remove
    # Remove only what this script wrote; a file that is not ours stays.
    if [ -f "$BIN" ] && grep -q "arboretum local launcher" "$BIN"; then rm -f "$BIN"; fi
    rm -f "$DESKTOP" "$ICON"
    rm -rf "$APPDIR"
    refresh_caches
    echo "Removed the local launcher. The repo checkout and your settings are untouched."
    exit 0
fi

stage=translations
# Translations are built, not committed; without them the GUI is English only.
python3 "$REPO/tools/i18n.py" compile >/dev/null

stage=dependencies
# Runtime needs only Debian packages (D17); say which ones are missing
# instead of failing later with a Python traceback.
# A desktop may already have GtkSourceView but lack its Python typelib.
# Keep this launcher unprivileged by using the matching Debian package
# locally. Only the typelib is copied, never package scripts or libraries.
source_typelib=""
if ! python3 -c 'import gi; gi.require_version("GtkSource", "5")' 2>/dev/null; then
    version=$(dpkg-query -W -f='${Version}' libgtksourceview-5-0 2>/dev/null || true)
    if [ -n "$version" ] && [ -f "$APPDIR/typelib/GtkSource-5.typelib" ] &&
        [ "$(cat "$APPDIR/typelib/version" 2>/dev/null || true)" = "$version" ]; then
        source_typelib="$APPDIR/typelib/GtkSource-5.typelib"
    elif [ -n "$version" ]; then
        scratch=$(mktemp -d)
        if (cd "$scratch" && apt-get download "gir1.2-gtksource-5=$version" &&
            dpkg-deb -x ./*.deb unpacked); then
            source_typelib=$(find "$scratch/unpacked/usr/lib" -name GtkSource-5.typelib -type f -print -quit)
        fi
    fi
    if [ -z "$source_typelib" ]; then
        missing="$missing gir1.2-gtksource-5"
    fi
fi
python3 -c 'import ctypes; ctypes.CDLL("libmd4c-html.so.0")' 2>/dev/null || missing="$missing libmd4c-html0"
command -v git >/dev/null 2>&1 || missing="$missing git"
python3 - <<'EOF' || missing="$missing python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-secret-1"
import sys
if sys.version_info < (3, 13):
    raise SystemExit(1)
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Secret", "1")
from gi.repository import Adw, Gtk, Secret  # noqa: F401
EOF
if [ -n "$missing" ]; then
    echo "Missing packages. Install them with:" >&2
    echo "  sudo apt install$missing" >&2
    exit 1
fi

# What the .deb only recommends: the app runs without it, so a note, not a stop.
# Without wl-clipboard, text copied in programs in the terminal panel never
# reaches other apps (D91).
command -v wl-copy >/dev/null 2>&1 || {
    echo "Recommended package missing (copying out of the terminal panel, D91):" >&2
    echo "  sudo apt install wl-clipboard" >&2
}

stage=copy
# The copy keeps the checkout's layout (build/locale next to the package), so
# the app finds its translations the same way. Swapped in whole.
rm -rf "$APPDIR.new"
mkdir -p "$APPDIR.new/build"
if [ -n "$source_typelib" ]; then
    install -Dm644 "$source_typelib" "$APPDIR.new/typelib/GtkSource-5.typelib"
    echo "$version" > "$APPDIR.new/typelib/version"
    GI_TYPELIB_PATH="$APPDIR.new/typelib" python3 -c 'import gi; gi.require_version("GtkSource", "5"); from gi.repository import GtkSource'
fi
cp -r "$REPO/arboretum" "$APPDIR.new/"
cp -r "$REPO/build/locale" "$APPDIR.new/build/"
find "$APPDIR.new" -name __pycache__ -prune -exec rm -rf {} +
rm -rf "$APPDIR"
mv "$APPDIR.new" "$APPDIR"

stage=launcher
mkdir -p "$(dirname "$BIN")" "$(dirname "$DESKTOP")"
cat > "$BIN" <<EOF
#!/bin/sh
# arboretum local launcher (setup.sh); runs a copy of $REPO
if [ -d "$APPDIR/typelib" ]; then
    export GI_TYPELIB_PATH="$APPDIR/typelib\${GI_TYPELIB_PATH:+:\$GI_TYPELIB_PATH}"
fi
export PYTHONPATH="$APPDIR\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m arboretum "\$@"
EOF
chmod 755 "$BIN"

install -Dm644 "$REPO/data/icons/$APP.svg" "$ICON"
# Absolute Exec: ~/.local/bin is not on PATH in every desktop session.
sed "s|^Exec=arboretum |Exec=$BIN |" "$REPO/data/$APP.desktop" > "$DESKTOP"
refresh_caches

echo "Installed: 'Arboretum' in the app menu, 'arboretum' in the terminal."
echo "If Arboretum is running, choose Quit from its menu and reopen it to load the update."
case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *) echo "Note: $HOME/.local/bin is not on PATH yet; log out and in once." ;;
esac
