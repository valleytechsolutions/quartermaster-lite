"""What each aircraft and LoRa log holds, for its row in Logs. The small table beside a log is read once, on a thread."""

import calendar
import csv
import queue
import threading
import time

from quartermaster.aircraft import adsb
from quartermaster.logbook import drives
from quartermaster.lora import mesh

LIMIT = 2048
_known = {}
_wanted = queue.SimpleQueue()
_lock = threading.Lock()
_reader = None


def _epoch(text):
    try:
        return calendar.timegm(time.strptime(text, "%Y-%m-%d %H:%M:%S"))
    except ValueError:
        return None


def read(path):
    """{"count", "placed", "seconds"}, or {} when its table is missing or damaged."""
    aircraft = adsb.is_aircraft(path)
    place = "ClosestLatitude" if aircraft else "OwnLatitude"
    count = placed = 0
    times = []
    try:
        with open((adsb if aircraft else mesh).summary_path(path), encoding="utf-8", errors="replace", newline="") as table:
            for row in csv.DictReader(table):
                count += 1
                placed += bool(row.get(place))
                times += filter(None, (_epoch(row.get(key) or "") for key in ("FirstSeen", "LastSeen")))
    except (OSError, csv.Error):
        return {}
    return {"count": count, "placed": placed, "seconds": max(times) - min(times) if times else 0}


def _work():
    while True:
        key, path, app = _wanted.get()
        try:
            found = read(path)
        except Exception:
            found = {}
        with _lock:
            _known[key] = found
        app.call_soon(lambda app=app: setattr(app, "dirty", True))


def look(app, entry):
    """What the log holds, or None until it has been read. Never waits for the disk."""
    global _reader
    key = str(entry["path"]), entry["size"]
    with _lock:
        if key in _known:
            return _known[key]
        if len(_known) >= LIMIT:
            _known.clear()
        _known[key] = None
        if _reader is None:
            _reader = threading.Thread(target=_work, daemon=True, name="log-tables")
            _reader.start()
    _wanted.put((key, entry["path"], app))
    return None


def wardrives(files):
    """The start stamps of the saved wardrives, which an aircraft or LoRa log of a drive shares."""
    return {name.split(".")[0] for entry in files if not (entry.get("aircraft") or entry.get("mesh")) for name in drives.names(entry)}


def words(app, entry, driven, full=True):
    """One line on an aircraft or LoRa log: what it holds, and with full where it was heard and for how long."""
    found = look(app, entry)
    aircraft = entry.get("aircraft")
    if not found:
        said = ["Aircraft" if aircraft else "LoRa nodes"]
    else:
        said = ["{:,} {}".format(found["count"], "aircraft" if aircraft else "node" if found["count"] == 1 else "nodes")]
        if found["placed"]:
            said.append("{:,} mapped".format(found["placed"]))
    if full:
        said.append("Wardrive" if entry["name"].split(".")[0].split("-part")[0] in driven else "Listening")
        minutes = round(found["seconds"] / 60) if found else 0
        if minutes:
            said.append("%d min" % minutes if minutes < 60 else "%d h %02d min" % divmod(minutes, 60))
    return "  ·  ".join(said)
