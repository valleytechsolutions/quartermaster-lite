#!/bin/sh
# Disposable CI container only. Do not run on a user's installation.
set -eu
test "$(id -u)" = 0
test "$(id -u lite-test)" -ge 1000
test -f /.dockerenv || { echo 'Requires a disposable container.' >&2; exit 1; }
package=$(find "$PWD/build" -maxdepth 1 -name 'quartermaster-lite-desktop_*_all.deb' -print -quit)
runuser -u lite-test -- env SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
    timeout --signal=TERM --kill-after=10 12 /usr/bin/quartermaster-lite-desktop --window --no-splash >/tmp/lite-smoke.log 2>&1 || result=$?
case "${result:-0}" in 0|124) ;; *) cat /tmp/lite-smoke.log; exit 1;; esac
if grep -E 'Traceback|Cannot open the screen' /tmp/lite-smoke.log; then exit 1; fi
profile=/home/lite-test/.local/state/quartermaster-lite
runuser -u lite-test -- mkdir -p "$profile/data"
printf '%s\n' '{"drive_alert_volume":"low","wifi_pause":null,"drive_alert_types":[]}' >"$profile/config.json"
printf 'preserve test log\n' >"$profile/data/example.csv"
before=$(sha256sum "$profile/config.json" "$profile/data/example.csv")
apt-get install --reinstall -y "$package"
test "$before" = "$(sha256sum "$profile/config.json" "$profile/data/example.csv")"
apt-get remove -y quartermaster-lite-desktop
test "$before" = "$(sha256sum "$profile/config.json" "$profile/data/example.csv")"
test ! -f /usr/bin/quartermaster-lite-desktop
test ! -f /usr/lib/systemd/system/quartermaster-lite-radio.socket
echo 'Desktop startup, upgrade and removal preserved the saved profile.'
