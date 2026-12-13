"""Local utilities available only in the dedicated HackberryPi session."""

import os
from pathlib import Path
import subprocess

PROFILE = Path("/etc/quartermaster-lite/appliance")
TOOLS = {
    "cm5_terminal": ("Terminal", ("/usr/bin/lxterminal", "--no-remote", "--geometry=75x26")),
    "cm5_browser": ("Chromium", ("/usr/bin/chromium", "--no-first-run",
                                  "--no-default-browser-check", "--disable-background-mode",
                                  "--guest", "--start-maximized", "--ozone-platform=wayland")),
}


def enabled():
    return os.environ.get("QMLITE_SESSION") == "hackberry" and PROFILE.is_file()


class Utilities:
    """Launch fixed commands as the desktop user. SDL continues drawing behind the tool."""

    def __init__(self):
        self.children = {}

    def reap(self, app):
        for key, process in list(self.children.items()):
            status = process.poll()
            if status is not None:
                del self.children[key]
                if status:
                    app.toast("%s exited (%d)" % (TOOLS[key][0], status))

    def launch(self, key, app):
        if not enabled() or os.geteuid() == 0:
            app.toast("Open from the handheld session")
            return
        self.reap(app)
        label, command = TOOLS[key]
        if key in self.children:
            app.toast("%s open. Use Alt+Tab." % label)
            return
        env = os.environ.copy()
        for name in ("QMLITE_SESSION", "SDL_VIDEODRIVER", "PYTHONPATH"):
            env.pop(name, None)
        try:
            self.children[key] = subprocess.Popen(command, cwd=Path.home(), env=env, stdin=subprocess.DEVNULL,
                                                 close_fds=True)
        except OSError:
            app.toast("%s could not start" % label)
        else:
            app.toast("Opening %s" % label)
