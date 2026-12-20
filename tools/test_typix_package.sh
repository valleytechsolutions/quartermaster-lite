#!/bin/sh
# Disposable CI container only. Never run against a user's installation.
set -eu
test "$(id -u)" = 0
test "$(id -u typix-test)" -ge 1000
test -f /.dockerenv || { echo 'Requires a disposable container.' >&2; exit 1; }
package=$(find "$PWD/build" -maxdepth 1 -name 'quartermaster-typix_*_all.deb' -print -quit)
runuser -u typix-test -- env SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
    timeout --signal=TERM --kill-after=10 12 /usr/bin/quartermaster-typix --window >/tmp/typix-smoke.log 2>&1 || result=$?
case "${result:-0}" in 0|124) ;; *) cat /tmp/typix-smoke.log; exit 1;; esac
if grep -E 'Traceback|Cannot open the display' /tmp/typix-smoke.log; then exit 1; fi
profile=/home/typix-test/.local/state/quartermaster-typix
runuser -u typix-test -- mkdir -p "$profile/data"
printf '%s\n' '{"drive_alert_volume":"low","wifi_pause":null,"drive_alert_types":[]}' >"$profile/config.json"
printf '%s\n' '{"version":1,"bindings":{"F13":"Logs"}}' >"$profile/shortcuts.json"
printf 'preserve test log\n' >"$profile/data/example.csv"
before=$(sha256sum "$profile/config.json" "$profile/shortcuts.json" "$profile/data/example.csv")
apt-get install --reinstall -y "$package"
test "$before" = "$(sha256sum "$profile/config.json" "$profile/shortcuts.json" "$profile/data/example.csv")"
apt-get remove -y quartermaster-typix
test "$before" = "$(sha256sum "$profile/config.json" "$profile/shortcuts.json" "$profile/data/example.csv")"
test ! -f /usr/bin/quartermaster-typix
test ! -f /usr/lib/systemd/system/quartermaster-typix-radio.socket
echo 'Typix startup, upgrade and removal preserved the profile and logs.'
