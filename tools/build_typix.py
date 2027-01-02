#!/usr/bin/env python3
"""Build the desktop Debian package from this checkout and its pinned core. Run on Linux."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scan_service  # noqa: E402
import update_service  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "vendor/Quartermaster-Typix"


def copy(source, destination, mode=0o644):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    destination.chmod(mode)


def stage(destination):
    version = re.search(r'__version__ = "([0-9.]+)"', (ROOT / 'qtypix/__init__.py').read_text())[1]
    app = destination / "usr/lib/quartermaster-typix"
    for source, relative in ((ROOT / "qtypix", "qtypix"), (ROOT / "qmlite", "qmlite"), (ROOT / "qmradio", "qmradio"), (ROOT / "qmrecord", "qmrecord"), (ROOT / "qmreport", "qmreport"), (ROOT / "qmhistory", "qmhistory"), (ROOT / "qmupdate", "qmupdate"), (CORE / "quartermaster", "vendor/Quartermaster-Typix/quartermaster")):
        shutil.copytree(source, app / relative, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".*"))
    for source, relative in ((ROOT / "LICENSE", "LICENSE"), (CORE / "LICENSE", "vendor/Quartermaster-Typix/LICENSE")):
        copy(source, app / relative)
    desktop = ROOT / "packaging/typix"
    for source, relative, mode in (
        (desktop / "launcher", "usr/bin/quartermaster-typix", 0o755),
        (desktop / "setup-user", "usr/sbin/quartermaster-typix-setup-user", 0o755),
        (desktop / "quartermaster-typix.desktop", "usr/share/applications/quartermaster-typix.desktop", 0o644),
        (ROOT / "qmlite/assets/icon.png", "usr/share/icons/hicolor/256x256/apps/quartermaster-typix.png", 0o644),
        (CORE / "packaging/radiod.py", "usr/lib/quartermaster-typix/radiod.py", 0o644),
        (CORE / "packaging/70-quartermaster.rules", "usr/lib/udev/rules.d/70-quartermaster-typix.rules", 0o644),
        (ROOT / "docs/typixdeck.md", "usr/share/doc/quartermaster-typix/README", 0o644),
    ):
        copy(source, destination / relative, mode)
    for suffix in ("socket", "service"):
        text = (CORE / ("packaging/quartermaster-radio." + suffix)).read_text()
        # Only names and paths change. The reviewed core helper and sandbox are preserved.
        # dbus-daemon cannot resolve transient service users on some Debian images.
        # postinst creates this non-login account; DynamicUser retains its hardening
        # while systemd uses the existing, statically allocated identity.
        text = text.replace("quartermaster-radio-helper", "quartermaster-typix-helper")
        text = text.replace("quartermaster-radio.", "quartermaster-typix-radio.")
        text = text.replace("/run/quartermaster/", "/run/quartermaster-typix/")
        text = text.replace("/usr/lib/quartermaster/", "/usr/lib/quartermaster-typix/")
        text = text.replace("quartermaster-radiod", "quartermaster-typix-radiod")
        path = destination / ("usr/lib/systemd/system/quartermaster-typix-radio." + suffix)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, newline="\n")
    scan_service.write(destination / "usr/lib/systemd/system", "quartermaster-typix", "Quartermaster Typix",
                       "/usr/lib/quartermaster-typix", "quartermaster-typix-helper")
    update_service.write(destination / "usr/lib/systemd/system", "quartermaster-typix", "Quartermaster Typix", "quartermaster-typix")
    control = destination / "DEBIAN"
    control.mkdir()
    for script in ("preinst", "postinst", "prerm", "postrm"):
        copy(desktop / script, control / script, 0o755)
    size = sum(p.stat().st_size for p in destination.rglob("*") if p.is_file()) // 1024
    (control / "control").write_text(f'''Package: quartermaster-typix
Version: {version}~preview1
Architecture: all
Maintainer: valleytechsolutions <178694271+valleytechsolutions@users.noreply.github.com>
Section: net
Priority: optional
Installed-Size: {size}
Depends: python3 (>= 3.11), python3-pil, python3-pygame, python3-numpy, python3-serial, python3-dbus, python3-cryptography, iw, wireless-regdb, iproute2, wireless-tools, network-manager, bluez, alsa-utils, pulseaudio-utils, ffmpeg, rtl-sdr, usb-modeswitch, libusb-1.0-0, ca-certificates, adduser, udev, systemd, procps
Recommends: libasound2-plugins, pipewire-bin
Suggests: pipewire-alsa, libspa-0.2-bluetooth, firmware-mediatek, firmware-realtek
Homepage: https://github.com/valleytechsolutions/quartermaster-lite
Description: Quartermaster interface for Linux handheld desktops
 Keyboard, pointer and touchscreen interface for the standard TypixDeck.
 Uses the pinned Quartermaster collection engine and a separate user profile.
''', newline="\n")
    for file in destination.rglob("*"):
        if file.is_dir():
            # copytree preserves source directory modes, including a Windows
            # checkout's permissive modes. Installed application code is read-only
            # to ordinary desktop users, including the root helper's imports.
            file.chmod(0o755)
        elif file.is_file():
            file.chmod(0o755 if file.stat().st_mode & 0o111 else 0o644)
    destination.chmod(0o755)
    return version


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "build")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        tree = Path(temporary) / "package"
        tree.mkdir()
        version = stage(tree)
        output = args.out.resolve() / f"quartermaster-typix_{version}~preview1_all.deb"
        env = dict(os.environ, SOURCE_DATE_EPOCH=os.environ.get("SOURCE_DATE_EPOCH", "1797116400"))
        subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "--build", str(tree), str(output)], check=True, env=env)
        print(output)


if __name__ == "__main__":
    main()
