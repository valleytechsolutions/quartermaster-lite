#!/bin/sh
# Install a reviewed desktop package. No login, desktop, boot or kernel changes.
set -eu
if [ "$(id -u)" != 0 ] || [ "$#" != 1 ] || [ ! -f "$1" ]; then
    echo 'Usage: sudo sh install.sh ./quartermaster-lite-desktop_VERSION_all.deb' >&2
    echo 'Build from source as a normal user: python3 tools/build_desktop.py' >&2
    exit 1
fi
package=$(readlink -f -- "$1")
test "$(dpkg-deb -f "$package" Package)" = quartermaster-lite-desktop || exit 1
apt-get install "$package"
if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ]; then
    /usr/sbin/quartermaster-lite-setup-user "$SUDO_USER"
fi
