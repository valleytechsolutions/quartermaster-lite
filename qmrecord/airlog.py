"""The aircraft heard on the Aircraft screen without a wardrive, kept for WDGWars and Wardrift.

They go into the store a wardrive keeps its aircraft in, and become the same dump1090 aircraft.json.gz in the logs
folder, so the uploader sends them as it sends a wardrive's. The file is finished when the screen closes, when a
wardrive takes the receiver over, and every hour, so a long watch goes up hour by hour. Until then it is a hidden
journal, which the next start finishes after a crash.
"""

from pathlib import Path
import threading
import time

from quartermaster.aircraft import adsb
from quartermaster.logbook import wigle
from quartermaster.logbook.gnss import gps_epoch
from quartermaster.system import faults

POLL_SECONDS = 5.0
JOURNAL_SECONDS = 30.0
ROLL_SECONDS = 3600.0
FRESH_SECONDS = 60.0


def target_for(logs, epoch):
    serial = 0
    while True:
        path = Path(logs) / wigle.log_filename(epoch, serial).replace(".wigle.csv", ".aircraft.json.gz")
        if not path.exists() and not adsb.journal_path(path).exists():
            return path
        serial += 1


def reports(rows, now, since=None):
    """The viewer's aircraft as an aircraft.json lists them. What was taken by the last look is left out."""
    out = []
    for seen, *_ in rows:
        if now - seen.last > FRESH_SECONDS or since is not None and seen.last <= since:
            continue
        item = {"hex": seen.hex, "seen": round(max(0.0, now - seen.last), 1)}
        said = {"flight": (seen.flight or "").strip(), "squawk": seen.squawk, "category": seen.category,
                "alt_baro": seen.altitude, "gs": seen.gs, "track": seen.heading, "rssi": seen.rssi}
        item.update({key: value for key, value in said.items() if value not in (None, "")})
        if seen.lat is not None and seen.pos_time is not None and now - seen.pos_time <= FRESH_SECONDS:
            item.update(lat=seen.lat, lon=seen.lon, seen_pos=round(max(0.0, now - seen.pos_time), 1))
        out.append(item)
    return out


class AirLog:
    """Keeps what one viewer hears. hold() is true while the finishing of older journals would take a new one."""

    def __init__(self, logs, viewer, gps, saved=lambda path, count: None, hold=lambda: False, clock=time.time,
                 roll=ROLL_SECONDS):
        self.logs, self.viewer, self.gps, self.saved, self.hold = Path(logs), viewer, gps, saved, hold
        self.clock, self.roll = clock, roll
        self.sky = self.target = self.journal = None
        self._began = self._journaled = 0.0
        self._since = None
        self._lock = threading.RLock()
        self._ended = threading.Event()
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True, name="aircraft-log")
        self._thread.start()
        return self

    def _run(self):
        while not self._ended.wait(POLL_SECONDS):
            try:
                self.step()
            except Exception:
                faults.note("Aircraft log")

    def stop(self):
        """One last look, then the file."""
        self._ended.set()
        if self._thread is not None:
            self._thread.join(POLL_SECONDS)
        try:
            self.step()
        except Exception:
            faults.note("Aircraft log")
        return self.finish()

    def _epoch(self):
        return gps_epoch(self.gps.snapshot(), self.clock())

    def step(self):
        with self._lock:
            if self.viewer.status().get("shared"):
                self.finish()       # the wardrive logs them from here on
                self._since = self.viewer.mono()
                return
            epoch = self._epoch()
            if epoch < wigle.MIN_EPOCH:
                return
            now = self.viewer.mono()
            heard = reports(self.viewer.planes("latest"), now, self._since)
            self._since = now
            if heard:
                if self.sky is None:
                    self.sky, self.target = adsb.Sky(), target_for(self.logs, epoch)
                    self.journal = adsb.journal_path(self.target)
                    self._began = self._journaled = time.monotonic()
                self.sky.update({"now": epoch, "aircraft": heard}, epoch, self.viewer.here(self.gps.snapshot()))
            if self.sky is None:
                return
            if time.monotonic() - self._began >= self.roll:
                self.finish()
            elif self.sky.changed and time.monotonic() - self._journaled >= JOURNAL_SECONDS and not self.hold():
                self._journaled = time.monotonic()
                try:
                    self.logs.mkdir(parents=True, exist_ok=True)
                    adsb.save_journal(self.journal, self.sky, self.target.name, self._stamp(epoch))
                except OSError:
                    faults.note("Saving the aircraft journal")

    def _stamp(self, epoch):
        return max([epoch] + [plane.last for plane in self.sky.planes.values()])

    def finish(self):
        """Write the file now. Returns it, or None when no aircraft was heard."""
        with self._lock:
            if self.sky is None:
                return None
            sky, target, journal, stamp = self.sky, self.target, self.journal, self._stamp(self._epoch())
            self.sky = self.target = self.journal = None
            try:
                self.logs.mkdir(parents=True, exist_ok=True)
                adsb.write(target, sky, stamp)
            except OSError:
                faults.note("Saving the aircraft log")
                return None         # its journal stays, and the next start finishes it
            journal.unlink(missing_ok=True)
        self.saved(target, len(sky))
        return target
