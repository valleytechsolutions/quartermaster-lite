"""The app's side of an update: what the page knows, and the hand-over to the window that stays open meanwhile."""

import errno
import json
import os
import socket
import sys

from qmupdate import releases, service

RESULT = "QM_UPDATE_RESULT"
DENIED = "Log out and back in once, so that this user may install updates."
WAIT = 900                   # s: apt may wait for another update to finish before it starts
LAUNCHERS = {"quartermaster-typix": "/usr/bin/quartermaster-typix",
             "quartermaster-lite-desktop": "/usr/bin/quartermaster-lite-desktop"}


def connect(path=None, timeout=5):
    link = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
    try:
        link.settimeout(timeout)
        link.connect(path or os.environ.get("QM_UPDATE_SOCKET") or "/nonexistent")
    except OSError:
        link.close()
        raise
    return link


def talk(link, **request):
    """Send one request and give every answer. The last one holds "ok"."""
    link.sendall(json.dumps(request).encode() + b"\n")
    with link.makefile("rb") as lines:
        for line in lines:
            said = json.loads(line)
            yield said
            if "ok" in said:
                return
    raise OSError(errno.ECONNRESET, "The update service stopped")


def blocked(path=None):
    """Why this user cannot install from here, or "" when they can."""
    try:
        with connect(path) as link:
            return "" if list(talk(link, cmd="hello"))[-1]["ok"] else "The update service does not answer."
    except PermissionError:
        return DENIED
    except (OSError, ValueError, KeyError):
        return "The update service is not running. Restart the device, or install the package by hand."


def installed(package, fallback):
    try:
        return service.installed(package) or fallback
    except OSError:
        return fallback


def look(package, fallback, opener=None, path=None):
    """(installed version, newer offer or None, why it cannot be installed here)."""
    current = installed(package, fallback)
    offer = releases.newest(package, current, opener)
    return current, offer, blocked(path) if offer else ""


def install(version, tell, path=None):
    """Follow the service through one install. Returns (worked, words); never raises."""
    try:
        with connect(path) as link:
            link.settimeout(WAIT)
            for said in talk(link, cmd="install", version=version):
                if "ok" not in said:
                    tell(said)
                elif said["ok"]:
                    return True, "Updated to version %s." % releases.shown(said.get("version"))
                else:
                    return False, str(said.get("text") or "The update did not finish.")[:300]
    except PermissionError:
        return False, DENIED
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    return False, "The update service stopped before it answered. Check the version in Settings."


def hand_over(package, current, version, arguments, execute=os.execv):
    """Put the update window in this process's place. Only returns when that fails."""
    try:
        execute(sys.executable, [sys.executable, "-B", "-m", "qmupdate.window", package, current, version, "--",
                                 *arguments])
    except OSError as exc:
        print("The update window did not open: %s" % exc, file=sys.stderr)


def reopen(package, arguments, worked, words, execute=os.execv):
    """Start the app again, old or new, and let it say how the update went."""
    os.environ[RESULT] = json.dumps({"ok": worked, "text": words})
    try:
        execute(LAUNCHERS[package], [LAUNCHERS[package], *arguments])
    except OSError as exc:
        print("%s Open Quartermaster again from the menu. (%s)" % (words, exc), file=sys.stderr)


def result():
    """How the last update went, once: (worked, words), or None."""
    try:
        said = json.loads(os.environ.pop(RESULT, "") or "null")
        return (said["ok"] is True, str(said["text"])[:300]) if said else None
    except (ValueError, KeyError, TypeError):
        return None
