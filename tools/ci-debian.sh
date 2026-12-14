#!/bin/sh
# Test and build the .deb in a clean Debian 13. GitHub Actions runs this in a
# debian:trixie container. Locally, on a copy so nothing root-owned lands in
# the checkout:
#   tar -c --exclude=.venv --exclude=build --exclude=dist --exclude=local.md . |
#     docker run --rm -i debian:trixie sh -c 'mkdir /src && cd /src && tar -x && tools/ci-debian.sh'
# Runtime pieces come from Debian packages only, so the suite sees what the
# .deb's users have; pytest and ruff go into a venv, as on the dev machines.
set -eu
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
    python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-secret-1 gir1.2-vte-3.91 \
    gir1.2-gtksource-5 gir1.2-webkit-6.0 libmd4c-html0 git dbus python3-venv dpkg-dev lintian desktop-file-utils appstream \
    >/dev/null
# The checkout belongs to another uid inside the container.
git config --global --add safe.directory "$PWD"
python3 -m venv --system-site-packages /tmp/venv
/tmp/venv/bin/pip install -q pytest ruff
/tmp/venv/bin/ruff check --no-cache .
python3 tools/i18n.py check
/tmp/venv/bin/pytest -p no:cacheprovider
python3 tools/build-deb.py
deb="$(python3 tools/build-deb.py --print)"
desktop-file-validate data/io.github.timemrah.Arboretum.desktop
appstreamcli validate --no-net data/io.github.timemrah.Arboretum.metainfo.xml
lintian --fail-on error,warning "$deb"
# The package must install and its launcher start on a clean system.
apt-get install -y -qq "./${deb#"$PWD"/}" >/dev/null
arboretum --version
