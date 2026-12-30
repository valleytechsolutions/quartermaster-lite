"""The desktop process and isolated scan workers must use the same helper."""

import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_source_and_isolated_worker_keep_lite_helper():
    env = dict(os.environ, QMLITE_DESKTOP="1")
    env.pop("QM_RADIO_SOCKET", None)
    code = """
import json, subprocess, sys
sys.path.insert(0, sys.argv[1])
import qmlite
qmlite.use_vendored()
from qmlite import desktop
desktop.configure()
from quartermaster.radio import helper_client, managed_scan
expected = desktop.SOCKET
assert helper_client.Client().path == expected
assert managed_scan.Lease.__init__.__defaults__[0].__defaults__[0] == expected
child = subprocess.run([sys.executable, '-I', '-c',
    'import sys; sys.path.insert(0, sys.argv[1]); from quartermaster.radio import helper_client; '
    'print(helper_client.Client().path)', str(qmlite.VENDOR)], capture_output=True, text=True, check=True)
assert child.stdout.strip() == expected
print(json.dumps({'socket': expected}))
"""
    result = subprocess.run([sys.executable, "-I", "-c", code, str(ROOT)], env=env,
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["socket"] == "/run/quartermaster-lite/radio.sock"
