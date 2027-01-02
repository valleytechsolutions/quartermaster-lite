"""A small searchable copy of the Wi-Fi and Bluetooth rows of every saved log.

A log is read once, after it is finished. Rows of one device that follow each other within seconds and a few steps are
kept as one sighting, so a parked hour does not fill the card. The logs themselves are only read, never changed, and
deleting a log takes its rows out of here. Nothing in this file talks to a radio or a site.
"""

import csv
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import threading
import time

from quartermaster.logbook import unlocated, wigle
from quartermaster.logbook.tracker import WIFI, distance_m
from quartermaster.modes import report

VERSION = 1
MERGE_SECONDS, MERGE_METERS, LONGEST = 30, 20.0, 60
VISIT_GAP = 600                 # seconds without the device that end a visit
STAY_GAP = 1800                 # seconds away from a place that end a stay
TRACK_STEP = 15.0               # meters between two points of a drawn route
LIMIT = 1000                    # rows a list holds
METERS = 111_195.0
TABLES = """
CREATE TABLE logs(id INTEGER PRIMARY KEY, path TEXT UNIQUE, stamp TEXT, first INTEGER, last INTEGER, track TEXT);
CREATE TABLE devices(id INTEGER PRIMARY KEY, kind TEXT, mac TEXT, name TEXT DEFAULT '', security TEXT DEFAULT '',
  band TEXT DEFAULT '', channel INTEGER DEFAULT 0, logs INTEGER DEFAULT 0, times INTEGER DEFAULT 0, first INTEGER,
  last INTEGER, rssi INTEGER, UNIQUE(kind, mac));
CREATE TABLE names(device INTEGER, name TEXT, UNIQUE(device, name));
CREATE TABLE seen(log INTEGER, device INTEGER, first INTEGER, last INTEGER, times INTEGER, rssi INTEGER, lat REAL, lon REAL);
CREATE INDEX seen_device ON seen(device);
CREATE INDEX seen_log ON seen(log);
CREATE INDEX seen_first ON seen(first);
CREATE INDEX seen_place ON seen(lat, lon);
"""


class Canceled(Exception):
    pass


def _position(lat, lon):
    try:
        lat, lon = float(lat), float(lon)
    except ValueError:
        return None, None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or abs(lat) < 1e-6 and abs(lon) < 1e-6:
        return None, None
    return lat, lon


def files_of(path):
    """Every file with rows of this log: itself and, beside it, what was heard without a GPS fix."""
    path = Path(path)
    nofix = [other for other in unlocated.companions(path) if ".nofix" in other.name]
    return nofix if unlocated.is_local(path) else [path] + nofix


def stamp(path):
    """Changes when any file of the log does."""
    return " ".join("%s:%d:%d" % (file.name, file.stat().st_size, file.stat().st_mtime_ns) for file in files_of(path))


def rows(path):
    """(kind, mac, name, auth, text time, channel, frequency, rssi, lat, lon) of every whole row."""
    for file in files_of(path):
        if unlocated.is_local(file):
            with open(file, encoding="utf-8", errors="replace", newline="") as source:
                for row in csv.DictReader(source):
                    try:
                        yield row["Type"], row["MAC"], row["SSID"], row["AuthMode"], row["FirstSeen"], row["Channel"], \
                            row["Frequency"], int(row["RSSI"]), None, None
                    except (KeyError, TypeError, ValueError):
                        continue
        else:
            for row in wigle.rows(file):
                if row is not None:
                    yield (row[13], row[0], row[1], row[2], row[3], row[4], row[5], int(row[6]), *_position(row[7], row[8]))


class Store:
    """One connection for each call, so the reader and the searches never wait on each other's thread."""

    def __init__(self, root):
        self.path = Path(root) / "history" / "index.sqlite3"
        self._making = threading.Lock()

    def open(self, cancelled=None):
        # Two first calls at once would each find the other's half-made file locked.
        with self._making:
            con = self._open()
        if cancelled is not None:
            con.set_progress_handler(lambda: 1 if cancelled() else 0, 20000)
        return con

    def _open(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for attempt in (0, 1):
            con = sqlite3.connect(self.path, timeout=20)
            try:
                con.row_factory = sqlite3.Row
                con.execute("PRAGMA journal_mode=WAL")
                con.execute("PRAGMA synchronous=NORMAL")
                version = con.execute("PRAGMA user_version").fetchone()[0]
                if version != VERSION:
                    con.execute("BEGIN IMMEDIATE")
                    if con.execute("PRAGMA user_version").fetchone()[0] != VERSION:
                        for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
                            con.execute('DROP TABLE "%s"' % name)
                        for command in TABLES.split(";"):
                            con.execute(command)
                        con.execute("PRAGMA user_version=%d" % VERSION)
                    con.commit()
                return con
            except sqlite3.DatabaseError as exc:
                con.close()
                # A damaged copy is made again from the logs. A locked or full card is not damage.
                if attempt or isinstance(exc, sqlite3.OperationalError):
                    raise
                for end in ("", "-wal", "-shm"):
                    try:
                        os.unlink(str(self.path) + end)
                    except FileNotFoundError:
                        pass

    def ask(self, question, *args, cancelled=None, **options):
        con = self.open(cancelled)
        try:
            con.execute("BEGIN")            # one picture of the index, also while the reader changes it
            return getattr(self, "_" + question)(con, *args, **options)
        except sqlite3.OperationalError:
            if cancelled is not None and cancelled():
                raise Canceled() from None
            raise
        finally:
            con.close()

    # --- reading the logs --------------------------------------------------------------------------------------

    def refresh(self, paths, cancelled=lambda: False, progress=lambda done, total: None):
        """Read what is new or changed and forget what was deleted. Returns the logs that could not be read."""
        con, failed = self.open(), []
        try:
            known = {row["path"]: (row["id"], row["stamp"]) for row in con.execute("SELECT id, path, stamp FROM logs")}
            wanted, todo = {str(path) for path in paths}, []
            for path in paths:
                try:
                    now = stamp(path)
                except OSError:
                    continue
                if str(path) not in known or known[str(path)][1] != now:
                    todo.append((path, now))
            gone = [known[path][0] for path in known if path not in wanted]
            for log in gone:
                with con:
                    self._forget(con, log)
                    self._tidy(con)
            for done, (path, now) in enumerate(todo):
                progress(done, len(todo))
                try:
                    with con:
                        if str(path) in known:
                            self._forget(con, known[str(path)][0])
                        self._read(con, path, now, cancelled)
                        if str(path) in known:
                            self._tidy(con)
                except (OSError, ValueError, OverflowError, csv.Error) as exc:
                    # One log that cannot be read must not keep the others out.
                    failed.append((Path(path).name, str(exc)))
            if gone or todo:
                with con:
                    self._tidy(con)
                con.execute("PRAGMA optimize")
            return failed
        finally:
            con.close()

    def _forget(self, con, log):
        con.execute("CREATE TEMP TABLE IF NOT EXISTS touched(id INTEGER PRIMARY KEY)")
        con.execute("DELETE FROM temp.touched")
        con.execute("INSERT INTO temp.touched SELECT DISTINCT device FROM seen WHERE log=?", (log,))
        con.execute("DELETE FROM seen WHERE log=?", (log,))
        con.execute("DELETE FROM logs WHERE id=?", (log,))
        self._count(con)

    @staticmethod
    def _tidy(con):
        """Drop the devices that no log holds any more. Together with what removed their rows, so none is ever found."""
        con.execute("DELETE FROM names WHERE device IN (SELECT id FROM devices WHERE logs=0)")
        con.execute("DELETE FROM devices WHERE logs=0")

    @staticmethod
    def _count(con):
        """The totals of the devices in `touched`, worked out again from their sightings."""
        con.execute("""UPDATE devices SET (logs, times, first, last, rssi) = (SELECT COUNT(DISTINCT log),
          COALESCE(SUM(times), 0), MIN(first), MAX(last), MAX(rssi) FROM seen WHERE device=devices.id)
          WHERE id IN (SELECT id FROM temp.touched)""")

    def _read(self, con, path, now, cancelled):
        log = con.execute("INSERT INTO logs(path, stamp) VALUES(?, ?)", (str(path), now)).lastrowid
        days, known, ids, runs, out, track, line, last = {}, {}, {}, {}, [], [], [], None
        for number, (kind, mac, name, auth, text, channel, freq, rssi, lat, lon) in enumerate(rows(path)):
            if not number % report.CHECK_ROWS and cancelled():
                raise Canceled()
            when, rssi = report._epoch(text, days), max(-127, min(0, rssi))
            if when is not None and when < wigle.MIN_EPOCH:
                when = None                     # a clock that was never set
            mac = mac.upper()
            entry = ids.get((kind, mac))
            if entry is None:
                con.execute("INSERT OR IGNORE INTO devices(kind, mac) VALUES(?, ?)", (kind, mac))
                entry = ids[kind, mac] = [con.execute("SELECT id FROM devices WHERE kind=? AND mac=?", (kind, mac)).fetchone()[0],
                                          set()]
                if kind == WIFI:
                    spot = int(channel) if str(channel).isdigit() else 0
                    con.execute("UPDATE devices SET security=?, band=?, channel=? WHERE id=?",
                                (report._security(auth, known)[0], report._band(freq, spot), spot, entry[0]))
            device = entry[0]
            if name and name not in entry[1]:
                entry[1].add(name)
                con.execute("INSERT OR IGNORE INTO names VALUES(?, ?)", (device, name))
                con.execute("UPDATE devices SET name=? WHERE id=?", (name, device))
            run = runs.get(device)
            # [first, last, times, rssi, lat, lon, where the run began]
            if run and when is not None and run[0] is not None and 0 <= when - run[1] <= MERGE_SECONDS and \
                    when - run[0] <= LONGEST and (run[6] is None) == (lat is None) and \
                    (lat is None or distance_m(run[6], (lat, lon)) <= MERGE_METERS):
                run[1], run[2] = when, run[2] + 1
                if rssi > run[3]:
                    run[3:6] = rssi, lat, lon
            else:
                if run:
                    out.append((log, device, *run[:6]))
                runs[device] = [when, when, 1, rssi, lat, lon, None if lat is None else (lat, lon)]
            if when is not None and lat is not None and (last is None or when > last[0]):
                gap, step = (when - last[0], distance_m(last[1:], (lat, lon))) if last else (0, 0)
                if last is None or gap > report.GAP_SECONDS or step / gap > report.JUMP_MPS:
                    line = [[round(lat, 6), round(lon, 6), when]]
                    track.append(line)
                    last = when, lat, lon
                elif step >= TRACK_STEP:
                    line.append([round(lat, 6), round(lon, 6), when])
                    last = when, lat, lon
                elif gap >= 60:
                    last = when, lat, lon
            if len(out) >= 5000:
                con.executemany("INSERT INTO seen VALUES(?,?,?,?,?,?,?,?)", out)
                out.clear()
        out += [(log, device, *run[:6]) for device, run in runs.items()]
        con.executemany("INSERT INTO seen VALUES(?,?,?,?,?,?,?,?)", out)
        con.execute("UPDATE logs SET track=?, first=(SELECT MIN(first) FROM seen WHERE log=logs.id), "
                    "last=(SELECT MAX(last) FROM seen WHERE log=logs.id) WHERE id=?", (json.dumps(track), log))
        con.execute("CREATE TEMP TABLE IF NOT EXISTS touched(id INTEGER PRIMARY KEY)")
        con.execute("DELETE FROM temp.touched")
        con.executemany("INSERT INTO temp.touched VALUES(?)", ((entry[0],) for entry in ids.values()))
        self._count(con)

    # --- questions ---------------------------------------------------------------------------------------------

    def _totals(self, con):
        one = con.execute("SELECT (SELECT COUNT(*) FROM devices) AS devices, (SELECT COUNT(*) FROM logs) AS logs, "
                          "MIN(first) AS first, MAX(last) AS last FROM logs").fetchone()
        latest = con.execute("SELECT id, path, first, last FROM logs WHERE last IS NOT NULL ORDER BY last DESC LIMIT 1").fetchone()
        return dict(one, latest=dict(latest) if latest else None)

    def _logs(self, con):
        return [dict(row) for row in con.execute("SELECT id, path, first, last FROM logs WHERE first IS NOT NULL ORDER BY first DESC")]

    def _find(self, con, text="", kind="all", sort="Newest"):
        """Devices whose name or address holds every word, and how many there are."""
        where, values = _kind(kind, "d")
        for word in text.split():
            like = "%" + re.sub(r"([\\%_])", r"\\\1", word) + "%"
            parts, more = ["EXISTS(SELECT 1 FROM names n WHERE n.device=d.id AND n.name LIKE ? ESCAPE '\\')"], [like]
            bare = re.sub(r"[:.\-]", "", word).upper()
            if re.fullmatch(r"[0-9A-F]{2,12}", bare):
                parts.append("REPLACE(d.mac, ':', '') LIKE ?")
                more.append("%" + bare + "%")
            where.append("(" + " OR ".join(parts) + ")")
            values += more
        clause = " WHERE " + " AND ".join(where) if where else ""
        total = con.execute("SELECT COUNT(*) FROM devices d" + clause, values).fetchone()[0]
        order = {"Newest": "d.last DESC", "Most logs": "d.logs DESC, d.times DESC", "Strongest": "d.rssi DESC",
                 "Name": "d.name='', d.name COLLATE NOCASE"}[sort]
        found = con.execute("SELECT d.* FROM devices d%s ORDER BY %s, d.id LIMIT %d" % (clause, order, LIMIT), values)
        return {"rows": [dict(row) for row in found], "total": total}

    def _history(self, con, mac, kind="all"):
        """One address in every log: {"device", "visits", "names"} with the newest visit first, or None."""
        where, values = _kind(kind, "d")
        devices = con.execute("SELECT * FROM devices d WHERE " + " AND ".join(["d.mac=?"] + where) + " ORDER BY d.times DESC",
                              [mac.upper()] + values).fetchall()
        if not devices:
            return None
        marks = ",".join("?" * len(devices))
        ids = [row["id"] for row in devices]
        names = [row[0] for row in con.execute("SELECT DISTINCT name FROM names WHERE device IN (%s)" % marks, ids)]
        visits = []
        for row in con.execute("SELECT s.*, l.path FROM seen s JOIN logs l ON l.id=s.log WHERE s.device IN (%s) "
                               "ORDER BY s.log, s.first, s.last" % marks, ids):
            visit = visits[-1] if visits else None
            if visit and visit["log"] == row["log"] and (row["first"] is None) == (visit["last"] is None) and \
                    (row["first"] is None or row["first"] - visit["last"] <= VISIT_GAP):
                visit["times"] += row["times"]
                if row["last"] is not None:
                    visit["last"] = max(visit["last"], row["last"])
                if row["lat"] is not None:
                    visit["places"].append((row["lat"], row["lon"]))
                if row["rssi"] > visit["rssi"] or visit["lat"] is None and row["lat"] is not None:
                    visit.update(rssi=max(row["rssi"], visit["rssi"]))
                    if row["lat"] is not None:
                        visit.update(lat=row["lat"], lon=row["lon"], at=row["first"])
            else:
                visits.append(dict(row, at=row["first"], places=[(row["lat"], row["lon"])] if row["lat"] is not None else []))
        visits.sort(key=lambda visit: (visit["first"] is None, -(visit["first"] or 0)))
        device = dict(devices[0])
        for row in devices[1:]:
            device["times"] += row["times"]
            device["first"] = min(filter(None, (device["first"], row["first"])), default=None)
            device["last"] = max(filter(None, (device["last"], row["last"])), default=None)
            device["rssi"] = max(device["rssi"], row["rssi"])
            device["name"] = device["name"] or row["name"]
        device["logs"] = len({visit["log"] for visit in visits})
        return {"device": device, "visits": visits, "names": [name for name in names if name != device["name"]]}

    def _around(self, con, start=None, end=None, place=None, kind="all"):
        """Every device heard from start to end and within place = (lat, lon, meters). Either may be left out."""
        found = {}
        for row in self._inside(con, start, end, place, kind):
            entry = found.get(row["device"])
            if entry is None:
                entry = found[row["device"]] = {"device": row["device"], "first": row["first"], "last": row["last"], "times": 0,
                                                "rssi": -128, "lat": None, "lon": None, "in": {}}
            entry["times"] += row["times"]
            if row["first"] is not None:
                entry["first"] = min(filter(None, (entry["first"], row["first"])))
                entry["last"] = max(entry["last"] or 0, row["last"])
            if row["rssi"] > entry["rssi"]:
                entry.update(rssi=row["rssi"], lat=row["lat"], lon=row["lon"])
            entry["in"][row["log"]] = max(entry["in"].get(row["log"]) or 0, row["last"] or 0)
        logs = {row["id"]: dict(row) for row in con.execute("SELECT id, path, first, last FROM logs")}
        listed = sorted(found.values(), key=lambda entry: (-entry["rssi"], entry["device"]))
        used = {log for entry in listed for log in entry["in"]}
        for entry in listed[:LIMIT]:
            entry.update({key: value for key, value in dict(con.execute("SELECT * FROM devices WHERE id=?", (
                entry["device"],)).fetchone()).items() if key in ("kind", "mac", "name", "security", "band", "channel", "logs")})
            entry["log"] = logs[max(entry["in"], key=lambda log: entry["in"][log])]
        return {"rows": listed[:LIMIT], "total": len(listed), "logs": len(used),
                "nearest": None if listed else self._nearest(con, start, end, place, kind)}

    def _inside(self, con, start, end, place, kind="all"):
        where, values = _kind(kind, "d")
        if start is not None:
            # No sighting is longer than LONGEST, so the index on its start finds those that began just before.
            where += ["s.first BETWEEN ? AND ?", "s.last>=?"]
            values += [start - LONGEST, end, start]
        if place is not None:
            lat, lon, radius = place
            high = radius / METERS * 1.01
            where.append("s.lat BETWEEN ? AND ?")
            values += [lat - high, lat + high]
            if abs(lat) + high < 89:
                wide = high / math.cos(math.radians(abs(lat) + high))
                sides = [(lon - wide, lon + wide)]
                if lon - wide < -180:
                    sides.append((lon - wide + 360, 180))
                if lon + wide > 180:
                    sides.append((-180, lon + wide - 360))
                where.append("(" + " OR ".join("s.lon BETWEEN ? AND ?" for _ in sides) + ")")
                values += [edge for side in sides for edge in side]
        join = " JOIN devices d ON d.id=s.device" if kind != "all" else ""
        for row in con.execute("SELECT s.* FROM seen s%s WHERE %s" % (join, " AND ".join(where) or "1"), values):
            if place is None or distance_m(place[:2], (row["lat"], row["lon"])) <= place[2]:
                yield row

    def _nearest(self, con, start, end, place, kind="all"):
        """The closest time something was heard at the place, or anywhere without one."""
        if start is None:
            return None
        if place is None:
            where, values = _kind(kind, "d")
            seen = "seen s" + (" JOIN devices d ON d.id=s.device" if where else "")
            before, after = (con.execute("SELECT %s FROM %s WHERE %s" % (what, seen, " AND ".join([when] + where)),
                                         [edge] + values).fetchone()[0]
                             for what, when, edge in (("MAX(s.last)", "s.first<?", start), ("MIN(s.first)", "s.first>?", end)))
            times = [when for when in (before, after) if when is not None]
        else:
            times = [row["first"] for row in self._inside(con, None, None, place, kind) if row["first"] is not None]
        return min(times, key=lambda when: max(start - when, when - end), default=None)

    def _stays(self, con, place):
        """The times you were at a place, newest first: [{"first", "last", "devices", "log"}]."""
        stays, rows = [], [tuple(row) for row in self._inside(con, None, None, place) if row["first"] is not None]
        for log, device, first, last, *_ in sorted(rows, key=lambda row: row[2]):
            if stays and first - stays[-1]["last"] <= STAY_GAP:
                stays[-1]["last"] = max(stays[-1]["last"], last)
                stays[-1]["ids"].add(device)
            else:
                stays.append({"first": first, "last": last, "ids": {device}, "log": log})
        paths = dict(con.execute("SELECT id, path FROM logs").fetchall())
        return [{"first": stay["first"], "last": stay["last"], "devices": len(stay["ids"]), "path": paths[stay["log"]]}
                for stay in reversed(stays)]

    def _tracks(self, con):
        """Every route driven: [[lat, lon, epoch]], newest log first."""
        return [line for (track,) in con.execute("SELECT track FROM logs WHERE track IS NOT NULL ORDER BY first DESC")
                for line in json.loads(track)]


def _kind(kind, table):
    return {"all": ([], []), "wifi": (["%s.kind=?" % table], [WIFI]), "bluetooth": (["%s.kind<>?" % table], [WIFI])}[kind]


# --- what a person types ------------------------------------------------------------------------------------------

DAYS = ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%b %d %Y", "%d %b %Y", "%B %d %Y", "%d %B %Y")
SHORT = ("%m/%d", "%b %d", "%d %b", "%B %d", "%d %B")
HOURS = ("%H:%M:%S", "%H:%M", "%I:%M:%S %p", "%I:%M %p", "%I %p")


def read_time(text, now=None):
    """Seconds since 1970 of a local date and time as people write it, or None. Without a year it is the last such day."""
    now = time.time() if now is None else now
    text = " ".join(text.replace(",", " ").replace("T", " ").split()) if re.match(r"\d{4}-\d\d-\d\dT", text) else \
        " ".join(text.replace(",", " ").split())
    text = re.sub(r"(?<=\d)\s*([ap])\.?m\.?$", r" \1m", text, flags=re.I)
    today = time.localtime(now)
    lower = text.lower()
    for word, back in (("today", 0), ("yesterday", 1)):
        if lower.startswith(word):
            day = time.localtime(time.mktime((today.tm_year, today.tm_mon, today.tm_mday - back, 12, 0, 0, 0, 0, -1)))
            text = time.strftime("%Y-%m-%d", day) + text[len(word):]
    for hour in HOURS:
        for day in DAYS:
            try:
                made = time.strptime(text, day + " " + hour)
            except ValueError:
                continue
            return _local(made.tm_year, made)
        for day in SHORT:
            try:
                made = time.strptime("2024 " + text, "%Y " + day + " " + hour)     # a leap year, so Feb 29 can be read
            except ValueError:
                continue
            when = _local(today.tm_year, made)
            return when if when is not None and when <= now + 86400 else _local(today.tm_year - 1, made)
        try:
            made = time.strptime(text, hour)
        except ValueError:
            continue
        when = _local(today.tm_year, (0, today.tm_mon, today.tm_mday, *made[3:6]))
        return when if when <= now else _local(today.tm_year, (0, today.tm_mon, today.tm_mday - 1, *made[3:6]))
    return None


def _local(year, made):
    try:
        return int(time.mktime((year, *tuple(made)[1:6], 0, 0, -1)))
    except (ValueError, OverflowError):
        return None


def read_place(text):
    """(lat, lon) from "40.71, -74.00", "40.71 N 74.00 W" or a map link, or None."""
    link = re.search(r"[@=/](-?\d+\.\d+),\s*(-?\d+\.\d+)", text)
    if link:
        lat, lon = float(link[1]), float(link[2])
    else:
        parts = re.fullmatch(r"\s*([-+]?\d+(?:\.\d+)?)\s*°?\s*([NS]?)[\s,;]+([-+]?\d+(?:\.\d+)?)\s*°?\s*([EW]?)\s*", text, re.I)
        if not parts:
            return None
        lat = float(parts[1]) * (-1 if parts[2].upper() == "S" else 1)
        lon = float(parts[3]) * (-1 if parts[4].upper() == "W" else 1)
    return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 else None
