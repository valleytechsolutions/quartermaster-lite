#!/bin/sh
# Disposable CI container only. Never run against a user's installation.
set -eu
test "$(id -u)" = 0
test "$(id -u typix-test)" -ge 1000
test -f /.dockerenv || test -f /run/quartermaster-disposable-test || {
    echo 'Requires a disposable container or explicitly marked disposable VM.' >&2; exit 1;
}
# The scan and update services: installed, complete, and only ever started by systemd.
for unit in scan.socket scan.service update.socket update.service; do test -f "/usr/lib/systemd/system/quartermaster-typix-$unit"; done
status=0; /usr/bin/python3 -I -B /usr/lib/quartermaster-typix/qmradio/helper.py || status=$?
test "$status" = 2
status=0; /usr/bin/python3 -I -B /usr/lib/quartermaster-typix/qmupdate/service.py quartermaster-typix || status=$?
test "$status" = 2
package=$(find "$PWD/build" -maxdepth 1 -name 'quartermaster-typix_*_all.deb' -print -quit)
ffmpeg -nostdin -v error -f lavfi -i 'sine=frequency=440:duration=0.2' -y /tmp/typix-test.mp3
python3 -I - <<'PY'
import importlib.util
import grp
import os
import pwd
import shutil
import subprocess
import sys
sys.path.insert(0, '/usr/lib/quartermaster-typix')
import qtypix
qtypix.use_vendored()
from quartermaster.alerts import tones
samples = tones.read_sound('/tmp/typix-test.mp3')
assert len(samples) > 0 and float(abs(samples).max()) > 0
assert importlib.util.find_spec('cryptography') is not None
assert all(shutil.which(tool) for tool in ('rtl_adsb', 'usb_modeswitch', 'ip'))
account = pwd.getpwnam('quartermaster-typix-helper')
assert 0 < account.pw_uid < 1000
assert account.pw_gid == grp.getgrnam('quartermaster-typix-helper').gr_gid
assert account.pw_dir == '/nonexistent' and account.pw_shell == '/usr/sbin/nologin'
assert not os.path.exists(account.pw_dir)
lookup = subprocess.run(['getent', 'passwd', str(account.pw_uid)],
                        env=dict(os.environ, SYSTEMD_NSS_DYNAMIC_BYPASS='1'),
                        capture_output=True, text=True, check=True)
assert lookup.stdout.startswith('quartermaster-typix-helper:')
print('Non-login helper identity resolves with dynamic NSS lookups disabled.')
print('Installed MP3 decoding and receiver dependencies passed.')
PY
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
python3 -I - <<'PY'
import os
from pathlib import Path
import py_compile
import pwd
import re
root = Path('/usr/lib/quartermaster-typix')
for module in ('qtypix/__init__.py', 'vendor/Quartermaster-Typix/quartermaster/__init__.py'):
    source = root / module
    current, stamp = source.read_bytes(), source.stat()
    stale = re.sub(rb'(__version__ = ")[0-9.]*(")', lambda m: m[1] + b'9' * (len(m[0]) - len(m[1]) - len(m[2])) + m[2], current)
    assert stale != current and len(stale) == len(current)
    source.write_bytes(stale)
    os.utime(source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    py_compile.compile(str(source), doraise=True)
    source.write_bytes(current)
    os.utime(source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    # Earlier Windows-built packages had permissive code directories and
    # user-owned bytecode caches. A fresh-install permission check misses this.
    source.parent.chmod(0o777)
    cache = source.parent / '__pycache__'
    user = pwd.getpwnam('typix-test')
    os.chown(cache, user.pw_uid, user.pw_gid)
    cache.chmod(0o775)
PY
python3 -I -B - <<'PY'
import sys
sys.path.insert(0, '/usr/lib/quartermaster-typix')
import qtypix
qtypix.use_vendored()
import quartermaster
assert qtypix.__file__.startswith('/usr/lib/quartermaster-typix/')
assert quartermaster.__file__.startswith('/usr/lib/quartermaster-typix/')
assert set(qtypix.__version__) == {'9'} and set(quartermaster.__version__) == {'9'}
print('Reproduced stale same-size, same-timestamp Python caches before upgrade.')
PY
apt-get install --reinstall -y "$package"
test "$before" = "$(sha256sum "$profile/config.json" "$profile/shortcuts.json" "$profile/data/example.csv")"
python3 -I -B - <<'PY'
from pathlib import Path
import re
import sys
sys.path.insert(0, '/usr/lib/quartermaster-typix')
import qtypix
qtypix.use_vendored()
import quartermaster
for module in (qtypix, quartermaster):
    expected = re.search(r'__version__ = "([0-9.]+)"', Path(module.__file__).read_text())[1]
    assert module.__version__ == expected
assert not any(path.stat().st_mode & 0o022 for path in Path('/usr/lib/quartermaster-typix').rglob('*') if path.is_dir())
assert all(path.stat().st_uid == 0 for path in Path('/usr/lib/quartermaster-typix').rglob('*') if path.is_dir())
print('Upgrade removed stale bytecode and installed directories have safe permissions.')
PY
python3 tools/test_update.py quartermaster-typix "$package" typix-test
test "$before" = "$(sha256sum "$profile/config.json" "$profile/shortcuts.json" "$profile/data/example.csv")"
apt-get remove -y quartermaster-typix
test "$before" = "$(sha256sum "$profile/config.json" "$profile/shortcuts.json" "$profile/data/example.csv")"
test ! -f /usr/bin/quartermaster-typix
test ! -f /usr/lib/systemd/system/quartermaster-typix-radio.socket
test ! -f /usr/lib/systemd/system/quartermaster-typix-scan.socket
echo 'Typix startup, upgrade and removal preserved the profile and logs.'
