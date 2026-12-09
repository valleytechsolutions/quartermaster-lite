#!/bin/sh
# Installs Quartermaster Lite from this checkout on Raspberry Pi OS (Bookworm or Trixie, 64-bit).
# Run it from the folder you cloned with --recurse-submodules:   sudo ./install.sh
#
# It puts the app in /usr/lib/quartermaster-lite, the command in /usr/bin/quartermaster-lite, and Quartermaster's own
# radio helper (Deep scan, direct scans) in place, exactly as Quartermaster's Pi package installs it.
set -eu

if [ "$(id -u)" != 0 ]; then
    echo "Run it with sudo: sudo ./install.sh" >&2
    exit 1
fi
HERE=$(cd "$(dirname "$0")" && pwd)
ENGINE="$HERE/vendor/Quartermaster"
if [ ! -f "$ENGINE/quartermaster/__init__.py" ]; then
    echo "Quartermaster is missing from vendor/Quartermaster. Run: git submodule update --init" >&2
    exit 1
fi

apt-get update
apt-get install -y python3 python3-pil python3-serial python3-numpy python3-pygame \
    iw wireless-tools network-manager bluez rtl-sdr alsa-utils i2c-tools

APP=/usr/lib/quartermaster-lite
rm -rf "$APP"
mkdir -p "$APP/vendor"
cp -r "$HERE/qmlite" "$APP/qmlite"
mkdir -p "$APP/vendor/Quartermaster"
cp -r "$ENGINE/quartermaster" "$APP/vendor/Quartermaster/quartermaster"
cp "$HERE/LICENSE" "$APP/LICENSE"
python3 -m compileall -q "$APP" || true

cat > /usr/bin/quartermaster-lite <<EOF
#!/bin/sh
cd "$APP" && exec python3 -m qmlite "\$@"
EOF
chmod 755 /usr/bin/quartermaster-lite

# Quartermaster's radio helper, its socket and its rules, from the pinned Quartermaster.
mkdir -p /usr/lib/quartermaster
install -m 644 "$ENGINE/packaging/radiod.py" /usr/lib/quartermaster/radiod.py
install -m 644 "$ENGINE/packaging/quartermaster-radio.service" /lib/systemd/system/quartermaster-radio.service
install -m 644 "$ENGINE/packaging/quartermaster-radio.socket" /lib/systemd/system/quartermaster-radio.socket
install -m 644 "$ENGINE/packaging/70-quartermaster.rules" /etc/udev/rules.d/70-quartermaster.rules
getent group quartermaster-radio >/dev/null || addgroup --system quartermaster-radio
getent group quartermaster-usbreset >/dev/null || addgroup --system quartermaster-usbreset

# The person who ran sudo gets the screen, keyboard and touch, GPS ports, Bluetooth, Wi-Fi scans, the RTL-SDR, the
# speaker, the radio helper and the HackberryPi's battery gauge (i2c).
USER_NAME=${SUDO_USER:-}
if [ -n "$USER_NAME" ] && [ "$USER_NAME" != root ]; then
    for grp in video input render dialout bluetooth netdev plugdev audio i2c quartermaster-radio; do
        if getent group "$grp" >/dev/null; then
            usermod -aG "$grp" "$USER_NAME" || true
        fi
    done
fi
if ! grep -qs '^i2c-dev' /etc/modules; then
    echo i2c-dev >> /etc/modules
fi
modprobe i2c-dev 2>/dev/null || true

if [ -d /run/systemd/system ]; then
    systemctl daemon-reload || true
    systemctl enable --now quartermaster-radio.socket || true
fi
udevadm control --reload-rules 2>/dev/null || true

echo
echo "Quartermaster Lite is installed. Log out and back in once, then run: quartermaster-lite"
