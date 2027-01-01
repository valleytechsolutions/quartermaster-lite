#!/bin/sh
# Disposable CI container only. Do not run on a user's installation.
set -eu
test "$(id -u)" = 0
test "$(id -u lite-test)" -ge 1000
test -f /.dockerenv || test -f /run/quartermaster-disposable-test || {
    echo 'Requires a disposable container or explicitly marked disposable VM.' >&2; exit 1;
}
# The scan and update services: installed, complete, and only ever started by systemd.
for unit in scan.socket scan.service update.socket update.service; do test -f "/usr/lib/systemd/system/quartermaster-lite-$unit"; done
status=0; /usr/bin/python3 -I -B /usr/lib/quartermaster-lite-desktop/qmradio/helper.py || status=$?
test "$status" = 2
status=0; /usr/bin/python3 -I -B /usr/lib/quartermaster-lite-desktop/qmupdate/service.py quartermaster-lite-desktop || status=$?
test "$status" = 2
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
python3 -I - <<'PY'
import os
from pathlib import Path
import py_compile
import pwd
import re
root = Path('/usr/lib/quartermaster-lite-desktop')
for module in ('qmlite/__init__.py', 'vendor/Quartermaster/quartermaster/__init__.py'):
    source = root / module
    current, stamp = source.read_bytes(), source.stat()
    stale = re.sub(rb'(__version__ = ")[0-9.]*(")', lambda m: m[1] + b'9' * (len(m[0]) - len(m[1]) - len(m[2])) + m[2], current)
    assert stale != current and len(stale) == len(current)
    source.write_bytes(stale)
    os.utime(source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    py_compile.compile(str(source), doraise=True)
    source.write_bytes(current)
    os.utime(source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    source.parent.chmod(0o777)
    cache = source.parent / '__pycache__'
    user = pwd.getpwnam('lite-test')
    os.chown(cache, user.pw_uid, user.pw_gid)
    cache.chmod(0o775)
PY
python3 -I -B - <<'PY'
import sys
sys.path.insert(0, '/usr/lib/quartermaster-lite-desktop')
import qmlite
qmlite.use_vendored()
import quartermaster
assert set(qmlite.__version__) == {'9'} and set(quartermaster.__version__) == {'9'}
print('Reproduced stale same-size, same-timestamp Python caches before upgrade.')
PY
apt-get install --reinstall -y "$package"
test "$before" = "$(sha256sum "$profile/config.json" "$profile/data/example.csv")"
python3 -I -B - <<'PY'
from pathlib import Path
import re
import sys
sys.path.insert(0, '/usr/lib/quartermaster-lite-desktop')
import qmlite
qmlite.use_vendored()
import quartermaster
for module in (qmlite, quartermaster):
    expected = re.search(r'__version__ = "([0-9.]+)"', Path(module.__file__).read_text())[1]
    assert module.__version__ == expected
root = Path('/usr/lib/quartermaster-lite-desktop')
assert not any(path.stat().st_mode & 0o022 for path in root.rglob('*') if path.is_dir())
assert all(path.stat().st_uid == 0 for path in root.rglob('*') if path.is_dir())
print('Upgrade removed stale bytecode and restored installed directory permissions.')
PY
python3 tools/test_update.py quartermaster-lite-desktop "$package" lite-test
test "$before" = "$(sha256sum "$profile/config.json" "$profile/data/example.csv")"
apt-get remove -y quartermaster-lite-desktop
test "$before" = "$(sha256sum "$profile/config.json" "$profile/data/example.csv")"
test ! -f /usr/bin/quartermaster-lite-desktop
test ! -f /usr/lib/systemd/system/quartermaster-lite-radio.socket
test ! -f /usr/lib/systemd/system/quartermaster-lite-scan.socket
echo 'Desktop startup, upgrade and removal preserved the saved profile.'
