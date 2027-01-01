"""Listeners that keep what they hear: the LoRa screen's own, and a wardrive's with more presets and raw packets."""

from pathlib import Path
import time

from quartermaster.logbook import wigle
from quartermaster.lora import mesh, session
from quartermaster.system import faults

from qmrecord import channels

JOURNAL_SECONDS = 30.0
ROLL_SECONDS = 3600.0


class _Recorder:
    """Shared by both: the wider plan and the raw capture."""

    capture = None
    country = None          # set: the plan also visits the country's other presets
    _taps = ()

    def record(self, country=None, capture=None):
        self.country, self.capture = country, capture
        self.plan = self._wide(self.plan)
        return self

    def _wide(self, plan):
        return channels.widen(plan, self.country) if self.country else list(plan)

    def replan(self, plan):
        super().replan(self._wide(plan))

    @property
    def taps(self):
        return self._taps + ((_Recorder._keep,) if self.capture is not None else ())

    @taps.setter
    def taps(self, taps):
        self._taps = tuple(taps)

    def _keep(self, raw, rssi, snr, packet):
        fix = self.gps.snapshot()
        epoch = self._time(fix)
        place = None
        if wigle.usable(fix, epoch, self.max_hdop):
            accuracy = wigle.accuracy_m(fix)
            place = fix["latitude"], fix["longitude"], accuracy if accuracy != "" else None
        kind = session.kind_of(self.profile.protocol, raw, packet)
        self.capture.take(self.profile, raw, rssi, snr, packet, epoch, place, kind,
                          getattr(getattr(self.radio, "stick", None), "kind", "") or
                          ("lorapipe" if getattr(self.radio, "receive_only", False) else "sx1262"))

    def _listened(self):
        """Each setting once, for the file's list of what was listened to."""
        return list(dict.fromkeys(profile for profile in self.plan))


class RecordingListener(_Recorder, mesh.Listener):
    """A wardrive's listener."""

    def finish(self):
        self.index, self.plan = 0, self._listened()
        if self.capture is not None:
            self.capture.finish()
        return super().finish()

    def discard(self):
        if self.capture is not None:
            self.capture.discard()
        return super().discard()


class _Both(mesh.Mesh):
    """The nodes the screen shows, and those of the file being kept: the file ends every hour, the screen does not."""

    def __init__(self):
        super().__init__()
        self.kept = mesh.Mesh()

    def hear(self, *packet):
        self.kept.hear(*packet)
        return super().hear(*packet)


class RecordingSession(_Recorder, session.Session):
    """The LoRa screen's listening outside a wardrive, which ends up in the same mesh.json.gz as a wardrive's."""

    def __init__(self, gps, radio, plan, logs, saved=lambda path, count: None, hold=lambda: False,
                 roll=ROLL_SECONDS, **options):
        super().__init__(gps, radio, plan, **options)
        self.mesh = _Both()
        self.saved, self.hold, self.roll = saved, hold, roll
        # Never started: it only names, journals and writes the file, as it does in a wardrive.
        self.book = mesh.Listener(Path(logs), gps, None, (), clock=self.clock, epoch=self.epoch)
        self._began = self._journaled = None

    def _retime(self, delta):
        super()._retime(delta)
        self._sync()
        if self._began is not None:
            self.book._retime(delta)        # with its journal
        elif abs(delta) >= mesh.RETIME_SECONDS:
            self.mesh.kept.shift(delta)

    def _sync(self):
        self.book.mesh, self.book._offset = self.mesh.kept, self._offset

    def _save(self):
        now = time.monotonic()
        if not len(self.mesh.kept) or self.now() < wigle.MIN_EPOCH:
            return
        if self._began is None:
            self._sync()
            self.book.prepare(min(node.first for node in self.mesh.kept.nodes.values()))
            self._began = self._journaled = now
        if now - self._began >= self.roll:
            self.keep()
        elif self.mesh.kept.changed and now - self._journaled >= JOURNAL_SECONDS and not self.hold():
            self._journaled = now
            self._sync()
            try:
                self.book.logs.mkdir(parents=True, exist_ok=True)
                self.book.checkpoint()
            except OSError:
                faults.note("Saving the mesh journal")

    def keep(self):
        """Write the file of what was heard since the last one. Returns it, or None without a node."""
        with self._lock:
            kept = self.mesh.kept
            if not len(kept) or min(node.first for node in kept.nodes.values()) < wigle.MIN_EPOCH:
                return None
            if self._began is None:
                self.book.prepare(min(node.first for node in kept.nodes.values()))
            self._sync()
            self.mesh.kept, self._began = mesh.Mesh(), None
        self.book.plan = self._listened()
        try:
            self.book.logs.mkdir(parents=True, exist_ok=True)
            path = self.book.finish()
        except OSError:
            faults.note("Saving the mesh log")
            return None             # its journal stays, and the next start finishes it
        if path is not None:
            self.saved(path, len(kept))
        return path

    def finish(self):
        if self.capture is not None:
            self.capture.finish()
        return self.keep()
