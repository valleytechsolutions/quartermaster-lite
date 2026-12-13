#!/usr/bin/env python3
"""Add a user desktop shortcut for the packaged app without changing login or settings."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

LAUNCHER = Path("/usr/bin/quartermaster-lite-desktop")
APPLIANCE = Path("/etc/quartermaster-lite/appliance")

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
    if APPLIANCE.exists():
        raise SystemExit("This image has Lite built in. No desktop install is needed.")
    launcher = LAUNCHER
    if not launcher.is_file():
        raise SystemExit("Install quartermaster-lite-desktop with apt first. See INSTALL.txt.")
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    if not data.is_absolute():
        raise SystemExit("XDG_DATA_HOME must be an absolute path.")
    links = [desktop_dir() / "quartermaster-lite.desktop",
             data / "applications/quartermaster-lite-desktop.desktop"]
    previous = data / "applications/quartermaster-lite.desktop"
    for link in links + ([previous] if previous.exists() or previous.is_symlink() else []):
        if link.is_symlink() or (link.exists() and b'X-QMLite-Desktop=true' not in link.read_bytes().splitlines()):
            raise SystemExit("An existing shortcut was left untouched: %s" % link)
    flag = " --window" if target == "uconsole" else ""
    shortcut = f'''[Desktop Entry]
Type=Application
Name=Quartermaster Lite
Comment=Open Quartermaster Lite on this handheld
Exec={launcher}{flag}
TryExec={launcher}
Icon=quartermaster-lite
Terminal=false
Categories=Network;Utility;
StartupWMClass=quartermaster-lite
X-QMLite-Desktop=true
'''
    for link in links:
        write_file(link, shortcut.encode(), 0o755)
        print("Installed", link)
    if previous.exists():
        # Hide our legacy desktop ID so two different versions do not appear together.
        write_file(previous, b"[Desktop Entry]\nType=Application\nName=Quartermaster Lite\nHidden=true\nX-QMLite-Desktop=true\n", 0o644)
    print("Open Quartermaster Lite from the application menu or desktop.")
    print("If the desktop requests it, review the shortcut and choose Allow Launching.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device", choices=["hackberry", "uconsole"])
    install(parser.parse_args().device)
