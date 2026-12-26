"""Check the production initialization order, not a replacement client class."""

import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_source_and_isolated_worker_keep_typix_helper():
    env = dict(os.environ)
    env.pop("QM_RADIO_SOCKET", None)
    code = """
import json, subprocess, sys
sys.path.insert(0, sys.argv[1])
import qtypix
from qtypix import profile
profile.configure()
qtypix.use_vendored()
from quartermaster.radio import helper_client, managed_scan
expected = profile.RADIO_SOCKET
assert helper_client.Client().path == expected
assert managed_scan.Lease.__init__.__defaults__[0].__defaults__[0] == expected
child = subprocess.run([sys.executable, '-I', '-c',
    'import sys; sys.path.insert(0, sys.argv[1]); from quartermaster.radio import helper_client; '
    'print(helper_client.Client().path)', str(qtypix.VENDOR)], capture_output=True, text=True, check=True)
assert child.stdout.strip() == expected
print(json.dumps({'socket': expected}))
"""
    result = subprocess.run([sys.executable, "-I", "-c", code, str(ROOT)], env=env,
                            capture_output=True, text=True, timeout=20, check=True)
    assert json.loads(result.stdout)["socket"] == "/run/quartermaster-typix/radio.sock"
