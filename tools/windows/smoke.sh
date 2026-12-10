#!/bin/bash
# Install the built installer silently, start the installed app three times
# for screenshots (English, Turkish, Turkish without git), uninstall, and
# check that the uninstaller left nothing of the app. Runs in MSYS2 on the
# GitHub Windows runner after tools/windows/build.py (D89).
set -euo pipefail
# MSYS2 rewrites arguments that look like POSIX paths: "/S" became "S:/",
# the installer was not silent and waited on its first page for good.
export MSYS2_ARG_CONV_EXCL="*"
out="$PWD/build/windows/smoke"
rm -rf "$out"; mkdir -p "$out"
setup="$(python tools/windows/build.py --print)"
timeout 300 "$setup" /S
inst="$(cygpath -u "$LOCALAPPDATA")/Programs/Arboretum"
exe="$inst/Arboretum.exe"
test -f "$exe"
reg query 'HKCU\Software\Classes\.arboretum' >/dev/null

shot() {   # name, then extra environment
    local name="$1"; shift
    env "$@" XDG_CONFIG_HOME="$(cygpath -w "$out/$name/config")" \
        XDG_STATE_HOME="$(cygpath -w "$out/$name/state")" \
        ARBORETUM_SNAPSHOT="$(cygpath -w "$out/$name.png")" \
        timeout 180 "$exe"
    test -s "$out/$name.png" || { cat "$out/$name/state/arboretum/arboretum.log" || true; exit 1; }
}
shot en LANGUAGE=en
shot tr LANGUAGE=tr
shot tr-nogit LANGUAGE=tr ARBORETUM_NO_GIT=1
# Windows picks Turkish by itself only on a Turkish Windows; the runner is
# English, so this one must come out in English with no LANGUAGE set.
shot default

timeout 300 "$inst/Uninstall.exe" /S "_?=$(cygpath -w "$inst")"
test ! -e "$exe" && test ! -e "$inst/_internal"
! reg query 'HKCU\Software\Classes\.arboretum' >/dev/null 2>&1
echo "smoke ok"
