#!/bin/sh
# Run as root when assembling the dedicated image, after installing runtime packages.
set -eu
test "$(id -u)" = 0
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
engine="$root/vendor/Quartermaster"
for group in quartermaster-radio quartermaster-usbreset bluetooth; do
    getent group "$group" >/dev/null || addgroup --system "$group"
done
usermod -aG quartermaster-radio,bluetooth,plugdev,netdev,dialout,audio pi
install -D -m 644 "$engine/packaging/radiod.py" /usr/lib/quartermaster/radiod.py
install -D -m 644 "$engine/packaging/quartermaster-radio.socket" /etc/systemd/system/quartermaster-radio.socket
install -D -m 644 "$engine/packaging/quartermaster-radio.service" /etc/systemd/system/quartermaster-radio.service
install -D -m 644 "$engine/packaging/70-quartermaster.rules" /etc/udev/rules.d/70-quartermaster.rules
systemctl --root=/ enable quartermaster-radio.socket
python3 -B "$root/tools/scan_service.py" --folder /etc/systemd/system --name quartermaster-lite --title 'Quartermaster Lite' \
    --lib "$root" --user quartermaster-lite-helper
systemctl --root=/ enable quartermaster-lite-scan.socket
install -d /etc/polkit-1/rules.d
cat >/etc/polkit-1/rules.d/50-quartermaster-lite-network.rules <<'RULE'
polkit.addRule(function(action, subject) {
    if (subject.local && subject.active && subject.isInGroup("quartermaster-radio") &&
        ["org.freedesktop.NetworkManager.wifi.scan", "org.freedesktop.NetworkManager.network-control",
         "org.freedesktop.NetworkManager.settings.modify.system"].indexOf(action.id) !== -1) {
        return polkit.Result.YES;
    }
});
RULE
install -D -m 755 "$root/packaging/appliance/qm-wifi-country" /usr/local/libexec/qm-wifi-country
printf 'pi ALL=(root) NOPASSWD: /usr/local/libexec/qm-wifi-country\n' >/etc/sudoers.d/quartermaster-country
chmod 440 /etc/sudoers.d/quartermaster-country
visudo -cf /etc/sudoers.d/quartermaster-country
for tool in iw iwlist nmcli rtl_adsb rtl_fm rtl_test aplay; do command -v "$tool" >/dev/null; done
python3 -c 'import dbus, serial, numpy, PIL, pygame'
ldconfig -p | grep -q libusb-1.0
test -f /lib/firmware/mediatek/WIFI_RAM_CODE_MT7961_1.bin
test -f /lib/firmware/regulatory.db
