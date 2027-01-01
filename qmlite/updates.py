"""For copies that do not update themselves: says whether a newer Quartermaster Lite is out. Nothing is downloaded."""

from quartermaster.online import updates_check

from qmlite import __version__
from qmupdate import releases


def check(current=__version__, opener=None):
    try:
        offer = releases.newest("quartermaster-lite-desktop", current, opener)
    except releases.Offline as exc:
        return updates_check.OFFLINE, None, str(exc)
    except releases.ReleaseError as exc:
        return updates_check.UNKNOWN, None, str(exc)
    if offer is None:
        return updates_check.LATEST, current, "You have the newest version (%s)." % current
    return updates_check.GITHUB, offer.shown, "Quartermaster Lite %s is on GitHub. Run the installer again." % offer.shown
