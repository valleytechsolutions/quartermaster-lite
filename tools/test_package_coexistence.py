#!/usr/bin/env python3
"""Exercise both desktop packages together in a disposable Linux environment."""

import hashlib
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ("quartermaster-lite-desktop", "quartermaster-typix")
USER = "coexist-test"


def run(*args):
    result = subprocess.run(args, text=True, capture_output=True)
    if result.returncode:
        print(result.stdout, result.stderr, flush=True)
        result.check_returncode()
    return result.stdout


def fingerprint(path):
    info = path.lstat()
    data = (os.readlink(path).encode() if path.is_symlink() else path.read_bytes())
    return hashlib.sha256(data).hexdigest(), stat.S_IMODE(info.st_mode), info.st_uid, info.st_gid


def installed_files(package):
    return {Path(name): fingerprint(Path(name))
            for name in run("dpkg-query", "-L", package).splitlines()
            if Path(name).is_file() or Path(name).is_symlink()}


def main():
    if os.geteuid() != 0 or not any(Path(p).is_file() for p in (
            "/.dockerenv", "/run/quartermaster-disposable-test")):
        raise SystemExit("Run only in a disposable container or explicitly marked disposable VM.")
    os.chdir(ROOT)
    artifacts = {}
    for package, builder in zip(PACKAGES, ("build_desktop.py", "build_typix.py")):
        output = run("python3", str(ROOT / "tools" / builder), "--out", str(ROOT / "build/coexist"))
        artifacts[package] = output.strip().splitlines()[-1]
    run("useradd", "-m", "-s", "/bin/bash", USER)
    user = pwd.getpwnam(USER)
    home = Path(user.pw_dir)

    # Synthetic saved state, including a standalone profile. None is migrated or
    # rewritten by installing, reinstalling or removing either desktop package.
    preserved = {}
    for name in ("quartermaster-lite", "quartermaster-typix", "quartermaster"):
        profile = home / ".local/state" / name
        for relative, value in (("config.json", '{"wifi_pause":null,"drive_alert_volume":"low"}\n'),
                                ("data/example.csv", "preserve this test log\n")):
            path = profile / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(value)
            os.chown(path, user.pw_uid, user.pw_gid)
            preserved[path] = fingerprint(path)
    # Representative appliance/standalone files must also remain untouched.
    # Existing files are fingerprinted; a clean CI container receives sentinels.
    for name in ("/usr/lib/quartermaster/radiod.py",
                 "/usr/lib/systemd/system/quartermaster-radio.socket",
                 "/usr/lib/systemd/system/quartermaster-radio.service",
                 "/etc/quartermaster-lite/appliance",
                 "/boot/firmware/config.txt", "/etc/asound.conf"):
        path = Path(name)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("package coexistence fixture\n")
        preserved[path] = fingerprint(path)

    def unchanged(snapshot):
        for path, expected in snapshot.items():
            assert fingerprint(path) == expected, "Changed protected file: " + str(path)

    def install(package):
        run("apt-get", "install", "--reinstall", "--no-install-recommends", "-y", artifacts[package])

    def launch_versions():
        for package, module, vendor, title in (
                (PACKAGES[0], "qmlite", "Quartermaster", "Lite"),
                (PACKAGES[1], "qtypix", "Quartermaster-Typix", "Typix")):
            output = run("runuser", "-u", USER, "--", "/usr/bin/" + package, "--version")
            app = re.search(r'__version__ = "([0-9.]+)"', (ROOT / module / "__init__.py").read_text())[1]
            core = re.search(r'__version__ = "([0-9.]+)"',
                             (ROOT / "vendor" / vendor / "quartermaster/__init__.py").read_text())[1]
            assert output.strip() == f"Quartermaster {title} {app} (Quartermaster {core})"
            print(output.strip(), flush=True)

    # The dedicated Lite appliance must refuse a desktop-package replacement.
    blocked = subprocess.run(["apt-get", "install", "-y", artifacts[PACKAGES[0]]],
                             text=True, capture_output=True)
    assert blocked.returncode and "dedicated image" in blocked.stderr + blocked.stdout
    unchanged(preserved)
    appliance = Path("/etc/quartermaster-lite/appliance")
    marker = appliance.read_bytes()
    metadata = appliance.stat()
    appliance.unlink()  # The remaining scenarios represent an ordinary desktop.
    del preserved[appliance]

    for first, second in (PACKAGES, PACKAGES[::-1]):
        install(first)
        first_files = installed_files(first)
        install(second)
        second_files = installed_files(second)
        assert not set(first_files) & set(second_files), "Packages own overlapping files"
        unchanged(first_files)
        unchanged(preserved)
        launch_versions()
        install(first)
        unchanged(second_files)
        unchanged(preserved)
        run("apt-get", "remove", "-y", first)
        unchanged(second_files)
        unchanged(preserved)
        output = run("runuser", "-u", USER, "--", "/usr/bin/" + second, "--version")
        assert "Quartermaster" in output
        run("apt-get", "remove", "-y", second)
        unchanged(preserved)
        print("PASS: install/reinstall/remove order:", first, "then", second, flush=True)

    appliance.write_bytes(marker)
    os.chmod(appliance, stat.S_IMODE(metadata.st_mode))
    os.chown(appliance, metadata.st_uid, metadata.st_gid)
    # Typix is a separate application even on a Lite appliance. Its installation
    # must not remove the appliance guard or alter the existing image files.
    preserved[appliance] = fingerprint(appliance)
    install(PACKAGES[1])
    unchanged(preserved)
    run("apt-get", "remove", "-y", PACKAGES[1])
    unchanged(preserved)
    print("PASS: appliance guard, standalone files, separate profiles and package payloads preserved.")


if __name__ == "__main__":
    main()
