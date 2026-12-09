"""Asks GitHub whether a newer Quartermaster Lite is out. Nothing is downloaded."""

from quartermaster.online import updates_check

from qmlite import __version__

RELEASES = "https://api.github.com/repos/valleytechsolutions/quartermaster-lite/releases/latest"


def check(current=__version__, opener=updates_check.fetch):
    reached, released = updates_check._ask(opener, RELEASES, current, updates_check.github_version)
    if released is not None and updates_check.newer(released, current):
        return updates_check.GITHUB, released, "Quartermaster Lite %s is on GitHub. Run the installer again." % released
    if released is None:
        if not reached:
            return updates_check.OFFLINE, None, updates_check.OFFLINE_TEXT
        return updates_check.UNKNOWN, None, updates_check.UNKNOWN_TEXT
    return updates_check.LATEST, current, "You have the latest version (%s)." % current
