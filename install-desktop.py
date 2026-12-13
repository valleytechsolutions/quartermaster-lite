#!/usr/bin/env python3
"""Create a per-user install and desktop icon without changing the system login."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def desktop_dir():
    if shutil.which("xdg-user-dir"):
        result = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True)
        directory = Path(result.stdout.strip())
        if result.returncode == 0 and directory.is_absolute() and directory != Path.home():
            return directory
    return Path.home() / "Desktop"


def write_file(path, data, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        os.fchmod(f.fileno(), mode)
    os.replace(f.name, path)


def install(target):
    if os.geteuid() == 0:
        raise SystemExit("Run as your normal desktop user, without sudo.")
    if Path("/etc/quartermaster-lite/appliance").exists():
        raise SystemExit("This image has Lite built in. No desktop install is needed.")
    if sys.version_info < (3, 11):
        raise SystemExit("Python 3.11 or later is required.")
    if subprocess.run(["/usr/bin/python3", "-c", "import dbus, numpy, PIL, pygame, serial"],
                      env=dict(os.environ, PYGAME_HIDE_SUPPORT_PROMPT="1")).returncode:
        raise SystemExit("Install the Python packages in INSTALL.txt first.")
    src = Path(__file__).resolve().parent
    package = src / "vendor/Quartermaster/quartermaster"
    if not (package / "__init__.py").is_file():
        raise SystemExit("Use the desktop ZIP with the bundled core or clone with --recurse-submodules.")
    home = Path.home()
    data = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")
    if not data.is_absolute() or any(c in str(data) for c in '\r\n"$' + chr(96) + '\\%'):
        raise SystemExit("Choose a standard absolute XDG_DATA_HOME directory.")
    app = data / "quartermaster-lite"
    dest = app / "versions"
    links = [data / "applications/quartermaster-lite.desktop", desktop_dir() / "quartermaster-lite.desktop"]
    for link in links:
        if link.is_symlink() or (link.exists() and b'X-QMLite-Desktop=true' not in link.read_bytes().splitlines()):
            raise SystemExit("An existing shortcut was left untouched: %s" % link)
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as temporary:
        stage = Path(temporary)
        digest = hashlib.sha256()
        for folder in (src / "qmlite", package):
            for file in sorted(folder.rglob("*")):
                if not file.is_file() or "__pycache__" in file.parts or file.name.startswith("."):
                    continue
                if file.is_symlink():
                    raise SystemExit("Unexpected link in application files.")
                name = file.relative_to(src)
                content = file.read_bytes()
                digest.update(name.as_posix().encode() + b"\0" + hashlib.sha256(content).digest())
                write_file(stage / name, content, 0o644)
        for name in ("LICENSE", "vendor/Quartermaster/LICENSE"):
            write_file(stage / name, (src / name).read_bytes(), 0o644)
        subprocess.run(["/usr/bin/python3", "-B", "-m", "qmlite", "--version"], cwd=stage, check=True)
        release = dest / digest.hexdigest()[:16]
        if not release.exists():
            stage.rename(release)
    launcher = app / "start-lite"
    flag = "--window " if target == "uconsole" else ""
    program = '''#!/bin/sh
set -eu
umask 077
unset QMLITE_SESSION
profile="$HOME/.local/state/quartermaster-lite"
export QUARTERMASTER_CONFIG="$profile/config.json"
export QUARTERMASTER_ACCOUNTS="$profile/accounts.json"
export QUARTERMASTER_LORA_IDENTITY="$profile/lora-identity.json"
export QUARTERMASTER_HOME="$profile/data"
cd "$(dirname "$0")/versions/%s"
exec /usr/bin/python3 -B -m qmlite --display sdl %s"$@"
''' % (release.name, flag)
    write_file(launcher, program.encode(), 0o755)
    shortcut = f'''[Desktop Entry]
Type=Application
Name=Quartermaster Lite
Comment=Open Quartermaster Lite on this handheld
Exec="{launcher}"
Icon={release}/qmlite/assets/icon.png
Terminal=false
Categories=Utility;
X-QMLite-Desktop=true
'''
    for link in links:
        write_file(link, shortcut.encode(), 0o755)
        print("Installed", link)
    print("Open Quartermaster Lite from the application menu or desktop.")
    print("If the desktop asks for confirmation, review the launcher and choose Allow Launching.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device", choices=["hackberry", "uconsole"])
    install(parser.parse_args().device)
