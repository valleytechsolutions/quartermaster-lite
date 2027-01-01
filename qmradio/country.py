"""The country Linux applies to Wi-Fi. Without one Linux keeps every 6 GHz channel off and most of 5 GHz silent.

The country chosen in the app is the one that is asked for. Until somebody has chosen, the computer's own time zone
says where it is, and the app shows what it assumed.
"""

import os
from pathlib import Path
import time

from qmradio import nl80211

ZONE_TAB = Path("/usr/share/zoneinfo/zone.tab")
LOCALTIME, TIMEZONE = Path("/etc/localtime"), Path("/etc/timezone")


def valid(code):
    return isinstance(code, str) and len(code) == 2 and code.isascii() and code.isalpha() and code.isupper()


def zone(localtime=LOCALTIME, timezone=TIMEZONE, environ=os.environ):
    name = environ.get("TZ", "").lstrip(":")
    if "/" not in name or name.startswith("/"):
        try:
            name = os.path.realpath(localtime).split("zoneinfo/", 1)[1]
        except IndexError:
            try:
                name = timezone.read_text().strip()
            except OSError:
                name = ""
    return name


def from_zone(name=None, tab=ZONE_TAB):
    """The country this time zone is named for, or "" when it names none (UTC)."""
    name = zone() if name is None else name
    try:
        rows = [line.split("\t") for line in tab.read_text(encoding="utf-8").splitlines() if line[:1] not in ("", "#")]
    except OSError:
        return ""
    for row in rows:
        if len(row) > 2 and row[2] == name:
            return row[0] if valid(row[0]) else ""
    return ""


def wanted(cfg):
    """(country to ask Linux for or "", whether it is a guess)."""
    if cfg.get("country_set"):
        code = cfg.get("country")
        return (code, False) if valid(code) else ("", False)
    return from_zone(), True


def apply(client, link, cfg, settle=None):
    """Ask Linux for the country unless it has it already. Returns what Linux applies now."""
    code, guess = wanted(cfg)
    now = nl80211.country(link)
    # A guess never replaces a country that Linux already has from the system's own settings.
    if code and now != code and (not guess or now in ("", "00")):
        client.request("country", code=code)
        for _ in range(20):
            (settle or time.sleep)(0.1)
            now = nl80211.country(link)
            if now == code:
                break
    return now
