"""The scan service as it is installed: its units, who may use it, and what the packages ship."""
import importlib.util
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import scan_service  # noqa: E402

PRODUCTS = [("build_typix", "quartermaster-typix", "quartermaster-typix", "quartermaster-typix-helper", "packaging/typix"),
            ("build_desktop", "quartermaster-lite-desktop", "quartermaster-lite", "quartermaster-lite-helper", "packaging/desktop")]


@pytest.mark.parametrize("builder, package, name, user, scripts", PRODUCTS)
def test_each_package_ships_the_service_and_starts_it(tmp_path, builder, package, name, user, scripts):
    spec = importlib.util.spec_from_file_location(builder, ROOT / "tools" / (builder + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tree = tmp_path / "package"
    tree.mkdir()
    module.stage(tree)
    lib = tree / "usr/lib" / package
    for file in (ROOT / "qmradio").glob("*.py"):
        assert (lib / "qmradio" / file.name).read_bytes() == file.read_bytes()
    units = tree / "usr/lib/systemd/system"
    socket, service = ((units / (name + "-scan." + kind)).read_text() for kind in ("socket", "service"))
    assert "@" not in socket + service
    assert "ListenSequentialPacket=/run/%s/scan.sock" % name in socket
    assert "SocketGroup=quartermaster-radio" in socket and "SocketMode=0660" in socket
    assert "ExecStart=/usr/bin/python3 -I -B /usr/lib/%s/qmradio/helper.py" % package in service
    assert "User=" + user in service
    # Without the rules Linux knows no country, and 6 GHz stays off.
    assert " wireless-regdb," in (tree / "DEBIAN/control").read_text()
    postinst, prerm = ((ROOT / scripts / part).read_text() for part in ("postinst", "prerm"))
    assert user in postinst
    assert name + "-scan.socket" in postinst and name + "-scan.service" in postinst
    assert name + "-scan.socket" in prerm and name + "-scan.service" in prerm
    launcher = (ROOT / scripts / "launcher").read_text()
    assert "QM_SCAN_SOCKET=/run/%s/scan.sock" % name in launcher
    # The update service: only a package has it, and an update must not restart the service that is installing it.
    socket, service = ((units / (name + "-update." + kind)).read_text() for kind in ("socket", "service"))
    assert "@" not in socket + service
    assert "ListenStream=/run/%s/update.sock" % name in socket
    assert "SocketGroup=quartermaster-radio" in socket and "SocketMode=0660" in socket
    assert "ExecStart=/usr/bin/python3 -I -B /usr/lib/%s/qmupdate/service.py %s\n" % (package, package) in service
    assert "QM_UPDATE_SOCKET=/run/%s/update.sock" % name in launcher
    assert name + "-update.socket" in postinst and name + "-update.socket" in prerm
    assert name + "-update.service" not in postinst and name + "-update.service" in prerm


def test_the_service_gets_two_rights_and_no_more():
    service = dict(scan_service.units("x", "X", "/x", "x"))["x-scan.service"]
    lines = service.splitlines()
    for key in ("AmbientCapabilities", "CapabilityBoundingSet"):
        assert key + "=CAP_NET_ADMIN CAP_NET_RAW" in lines
    for guard in ("NoNewPrivileges=yes", "ProtectSystem=strict", "ProtectHome=yes", "DynamicUser=yes", "IPAddressDeny=any"):
        assert guard in lines


def test_the_helper_starts_alone_with_only_the_standard_library(tmp_path):
    # systemd runs it with -I: nothing from the user's environment or folders may be needed or read.
    (tmp_path / "json.py").write_text("raise SystemExit('a file of the current folder was imported')")
    found = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "qmradio/helper.py")], cwd=tmp_path, env={},
                           capture_output=True, text=True, timeout=20)
    assert "Traceback" not in found.stderr and "imported" not in found.stderr, found.stderr
