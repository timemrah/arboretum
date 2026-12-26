#!/bin/sh
# Make the repo checkout runnable as an installed app, for this user only, until
# the .deb exists (M4). Root only for missing Debian packages: it asks for the
# password and installs them itself. The code is copied to a folder of its own
# and the launcher runs that copy: the checkout may be in the middle of an edit
# (the maintainer once opened the app while Claude was changing it, and it
# failed to start). Run this again after a pull or a finished change.
#   ./setup.sh           install or refresh
#   ./setup.sh --remove  take it away (do this once the .deb is in)
set -e
stage=initialization
missing=""

finish_setup() {
    status=$?
    trap - EXIT
    set +e
    if [ "$status" -ne 0 ]; then
        printf '\nERROR: Arboretum setup failed during %s (exit %s).\n' "$stage" "$status" >&2
        if [ -n "$DISPLAY$WAYLAND_DISPLAY" ]; then
            # The stage that builds translations may not have run yet.
            python3 "$REPO/tools/i18n.py" compile >/dev/null 2>&1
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

stage=dependencies
# The same packages the .deb depends on and recommends (tools/build-deb.py; a
# test keeps the two lists equal), so both ways of installing give the same app.
# Runtime needs only Debian packages (D17).
REQUIRED="python3 python3-gi gir1.2-gtk-4.0 gir1.2-gtksource-5 gir1.2-webkit-6.0
    gir1.2-adw-1 gir1.2-secret-1 gir1.2-vte-3.91 libmd4c-html0 git"
RECOMMENDED="gnome-shell-extension-appindicator wl-clipboard libgtk-4-media-gstreamer
    gstreamer1.0-plugins-good gstreamer1.0-libav webp-pixbuf-loader"

# Names, of those given, of the packages that are not installed.
not_installed() {
    for package in "$@"; do
        state=$(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null || true)
        [ "$state" = installed ] || printf ' %s' "$package"
    done
}

# One root shell, so one password for all of it. apt is never allowed to remove
# a package to make room. A recommended package that cannot be installed is not
# a reason to stop.
INSTALL='export DEBIAN_FRONTEND=noninteractive
apt-get update || true
if [ -n "$1" ]; then apt-get install -y --no-remove $1 || exit 1; fi
if [ -n "$2" ]; then apt-get install -y --no-remove $2 || true; fi'

as_root() {
    if [ "$(id -u)" = 0 ]; then
        sh -c "$INSTALL" sh "$@"
    elif [ -n "$DISPLAY$WAYLAND_DISPLAY" ] && command -v pkexec >/dev/null 2>&1; then
        pkexec sh -c "$INSTALL" sh "$@"
    elif command -v sudo >/dev/null 2>&1; then
        sudo sh -c "$INSTALL" sh "$@"
    else
        return 1
    fi
}

required=$(not_installed $REQUIRED)
recommended=$(not_installed $RECOMMENDED)
if [ -n "$required$recommended" ]; then
    echo "Installing missing packages (asks for your password):$required$recommended"
    # A refused password is judged below, by what is still missing.
    as_root "$required" "$recommended" || true
    missing=$(not_installed $REQUIRED)
    if [ -n "$missing" ]; then
        echo "Missing packages. Install them with:" >&2
        echo "  sudo apt install$missing" >&2
        exit 1
    fi
    recommended=$(not_installed $RECOMMENDED)
    if [ -n "$recommended" ]; then
        echo "Recommended packages still missing; the app runs without them:" >&2
        echo "  sudo apt install$recommended" >&2
    fi
fi

stage=translations
# Translations are built, not committed; without them the GUI is English only.
python3 "$REPO/tools/i18n.py" compile >/dev/null

stage=copy
# The copy keeps the checkout's layout (build/locale next to the package), so
# the app finds its translations the same way. Swapped in whole.
rm -rf "$APPDIR.new"
mkdir -p "$APPDIR.new/build"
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
