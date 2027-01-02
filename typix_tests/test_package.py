import importlib.util
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def test_package_stages_current_core_and_separate_profile(tmp_path):
    spec = importlib.util.spec_from_file_location("build_typix", ROOT / "tools/build_typix.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tree = tmp_path / "package"
    tree.mkdir()
    module.stage(tree)
    app = tree / "usr/lib/quartermaster-typix"
    assert (app / "vendor/Quartermaster-Typix/quartermaster/__init__.py").read_bytes() == \
        (ROOT / "vendor/Quartermaster-Typix/quartermaster/__init__.py").read_bytes()
    assert (app / "qtypix/__main__.py").is_file()
    launcher = (tree / "usr/bin/quartermaster-typix").read_text()
    assert "-m qtypix" in launcher and "quartermaster-typix" in launcher
    assert "export QM_RADIO_SOCKET=/run/quartermaster-typix/radio.sock" in launcher
    assert "quartermaster-lite" not in launcher
    socket = (tree / "usr/lib/systemd/system/quartermaster-typix-radio.socket").read_text()
    assert "ListenSequentialPacket=/run/quartermaster-typix/radio.sock" in socket
    assert "SocketGroup=quartermaster-radio" in socket
    service = (tree / "usr/lib/systemd/system/quartermaster-typix-radio.service").read_text()
    original = (ROOT / "vendor/Quartermaster-Typix/packaging/quartermaster-radio.service").read_text()
    expected = original.replace("quartermaster-radio-helper", "quartermaster-typix-helper")
    expected = expected.replace("quartermaster-radio.", "quartermaster-typix-radio.")
    expected = expected.replace("/usr/lib/quartermaster/", "/usr/lib/quartermaster-typix/")
    expected = expected.replace("quartermaster-radiod", "quartermaster-typix-radiod")
    assert service == expected
    assert "DynamicUser=yes" in service
    assert "User=quartermaster-typix-helper" in service
    helper = (app / "vendor/Quartermaster-Typix/quartermaster/radio/helper_client.py").read_text()
    assert 'os.environ.get("QM_RADIO_SOCKET")' in helper
    control = (tree / "DEBIAN/control").read_text()
    assert "Version: 0.1.11~preview1" in control
    depends = next(line for line in control.splitlines() if line.startswith("Depends: "))
    packages = {item.strip().split()[0] for item in depends.removeprefix("Depends: ").split(",")}
    # A clean install must support the formats and USB receivers exposed by the UI,
    # including when the administrator disables apt's optional recommendations.
    assert {"ffmpeg", "python3-cryptography", "rtl-sdr", "usb-modeswitch",
            "iproute2", "ca-certificates", "adduser"} <= packages
    assert not {"python3-spidev", "python3-smbus", "python3-libgpiod"} & packages
    assert not any((tree / path).exists() for path in ("home", "boot", "etc/asound.conf"))
    assert all(path.stat().st_mode & 0o777 == 0o755 for path in tree.rglob("*") if path.is_dir())
    for name in ("preinst", "postinst", "prerm", "postrm"):
        assert b"\r\n" not in (tree / "DEBIAN" / name).read_bytes()
        subprocess.run(["sh", "-n", str(tree / "DEBIAN" / name)], check=True)
    assert b"\r\n" not in (tree / "usr/bin/quartermaster-typix").read_bytes()
    assert b"\r\n" not in (tree / "usr/sbin/quartermaster-typix-setup-user").read_bytes()


def test_existing_products_are_not_modified():
    # Typix must not move the existing Lite pin or replace its startup path.
    assert "vendor/Quartermaster" in (ROOT / "qmlite/__init__.py").read_text().replace('" / "', '/')
    assert "-m qmlite" in (ROOT / "packaging/desktop/launcher").read_text()
    assert "-m qtypix" not in (ROOT / "packaging/desktop/launcher").read_text()
