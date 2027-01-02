"""Every Wi-Fi adapter always working on the channels that are most overdue.

Drop-in for Quartermaster's WifiFleet: the same start, refresh, space, stop and status. One thread per adapter asks
the conductor for a slice of channels, has the radio visit them, reads what was heard and asks for the next slice. A
radio that fails, is unplugged or is busy for NetworkManager only loses its own slice: the others visit those channels
next. Results are handed on by another thread, so that logging never holds up a radio.
"""

from collections import deque
import errno
from pathlib import Path
import queue
import threading
import time

from qmradio import nl80211
from qmradio.conductor import Conductor, band as band_of_freq

SYS_NET = Path("/sys/class/net")
CONNECTED_DUTY = 0.6          # the radio that carries this device's own connection rests between slices
SPARED_DUTY = 0.3             # and rests more when another radio is free to do the work
BUILT_IN = 0.55               # of the networks an external aerial hears, a built-in one hears this many, until measured
MOVING = 3.0                  # metres a second. From here on a link that is slow for a moment matters less than the street
EARSHOT = 90.0                # metres of road along which a usual access point is heard
PACE_EVERY = 2.0
RECONNECT = 20.0              # seconds a radio that lost its connection is left alone to find it again
MAX_WAIT = 12.0
GIVE_UP = 3                   # slices without an answer before the status says so
QUEUE = 200
RECENT = 90.0


def boottime():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


class Events:
    """The kernel's own word on when a scan of one interface ended, and when the country changed."""

    def __init__(self, link=None):
        self.make = link or (lambda: nl80211.Netlink(groups=("scan", "regulatory")))
        self.changed = threading.Condition()
        self.counts, self.last, self.lost, self.rules = {}, {}, 0, 0
        self.stopped = False
        self.link = self.make()
        self.thread = threading.Thread(target=self._read, daemon=True, name="wifi-events")
        self.thread.start()

    def _read(self):
        while not self.stopped:
            try:
                found = self.link.events(0.5)
            except OSError:
                if self.stopped:
                    return
                time.sleep(0.5)
                continue
            if not found:
                continue
            with self.changed:
                for command, index in found:
                    if command is None:
                        self.lost += 1
                        self.rules += 1
                    elif command in (nl80211.RESULTS, nl80211.ABORTED) and index is not None:
                        self.counts[index] = self.counts.get(index, 0) + 1
                        self.last[index] = command
                    elif command in (nl80211.REG_CHANGE, nl80211.WIPHY_REG_CHANGE, nl80211.BEACON_HINT):
                        self.rules += 1
                self.changed.notify_all()

    def token(self, index):
        with self.changed:
            return self.counts.get(index, 0), self.lost

    def wait(self, index, token, seconds, halt):
        """"done", "aborted", "lost" (ask the kernel what it has), "silent" or "stopped"."""
        until = time.monotonic() + seconds
        with self.changed:
            while True:
                if halt.is_set() or self.stopped:
                    return "stopped"
                if self.counts.get(index, 0) != token[0]:
                    return "done" if self.last.get(index) == nl80211.RESULTS else "aborted"
                left = until - time.monotonic()
                if left <= 0:
                    return "lost" if self.lost != token[1] else "silent"
                self.changed.wait(min(left, 1.0))

    def wake(self):
        with self.changed:
            self.changed.notify_all()

    def stop(self):
        self.stopped = True
        self.wake()
        self.thread.join(2)
        self.link.close()


class Radio:
    def __init__(self, adapter, sys_net=SYS_NET):
        self.adapter, self.interface, self.sys_net = adapter, adapter["interface"], sys_net
        self.gone = threading.Event()
        self.error, self.outcome, self.sweeps, self.seconds = "", "unverified", 0, None
        self.channels, self.seen_rules, self.read_at = {}, None, -1e9
        self.silent = 0
        self.carried, self.left_alone = False, None      # had a connection at the last look, and until when to wait
        self.harvests = 0
        self.tunable, self.part = 0, 0.0      # channels it may use, and the share of them in the slice just ended

    def rest(self, seconds):
        self.gone.wait(seconds)

    def _read(self, name, default=""):
        try:
            return (self.sys_net / self.interface / name).read_text().strip()
        except OSError:
            return default

    @property
    def index(self):
        return int(self._read("ifindex", "0") or 0)

    @property
    def wiphy(self):
        return int(self._read("phy80211/index", "-1") or -1)

    @property
    def connected(self):
        return self._read("operstate") == "up"


def same(one, other):
    return all(one.get(k) == other.get(k) for k in ("phy", "mac", "usb_id", "driver"))


class TurboFleet:
    def __init__(self, adapters, sink, interval=0.0, client=None, connect=None, bands=None, events=None, link=nl80211.Netlink,
                 finish=None, conductor=None, keeper=None, speed=None, sys_net=SYS_NET, clock=time.monotonic):
        self.adapters, self.sink, self.interval, self.client = list(adapters), sink, interval, client
        self.bands = frozenset(bands) if bands else None
        self.link, self.sys_net, self.clock = link, sys_net, clock
        self.connect, self.tried = connect, -1e9
        self.finish = finish or (lambda net: net)
        self.conductor = conductor or Conductor()
        self.keeper = keeper
        self.speed, self.moving, self.paced = speed, False, -1e9
        self.make_events, self.events = events or Events, None
        self.stagger, self.spacing, self.performance = 0.0, {}, None
        self.lock = threading.Lock()
        self.radios, self.threads = {}, []
        self.stopped = threading.Event()
        self.known = {}
        self.recent = deque(maxlen=4000)
        self.pending = queue.Queue(QUEUE)
        self.deliverer = None
        self.country = ""
        self.counts = {"2.4": 0, "5": 0, "6": 0}

    scanners = property(lambda self: list(self.radios.values()))

    def start(self):
        self.events = self.make_events()
        self.deliverer = threading.Thread(target=self._deliver, daemon=True, name="wifi-results")
        self.deliverer.start()
        try:
            self.refresh(self.adapters)
        except BaseException:
            self.stop()
            raise

    def refresh(self, adapters):
        present = {a["interface"]: a for a in adapters}
        with self.lock:
            if self.stopped.is_set():
                return
            for name, radio in list(self.radios.items()):
                adapter = present.get(name)
                if adapter is None or not same(adapter, radio.adapter):
                    radio.gone.set()
                    self.conductor.remove_radio(name, self.clock())
                    del self.radios[name]
                else:
                    if adapter.get("turbo_bands") != radio.adapter.get("turbo_bands"):
                        radio.read_at = -1e9
                    radio.adapter = adapter
            delay = 0.0
            for name, adapter in present.items():
                if name in self.radios:
                    continue
                radio = self.radios[name] = Radio(adapter, self.sys_net)
                wait = 0.0
                if self.stagger and adapter.get("external"):
                    wait, delay = delay, delay + self.stagger
                thread = threading.Thread(target=self._run, args=(radio, wait), daemon=True, name="wifi-" + name)
                self.threads = [t for t in self.threads if t.is_alive()] + [thread]
                thread.start()
        self.events.wake()

    def _duty(self, radio):
        if not radio.connected:
            return 1.0
        with self.lock:
            others = [r for r in self.radios.values() if r is not radio and not r.error]
        return SPARED_DUTY if any(not r.connected for r in others) and not self.moving else CONNECTED_DUTY

    def _pace(self):
        """Tell the conductor how soon access points are out of earshot again. Without a GPS fix the last word stands."""
        now = self.clock()
        if self.speed is None or now - self.paced < PACE_EVERY:
            return
        self.paced = now
        try:
            speed = self.speed()
        except Exception:
            self._note("Speed for the Wi-Fi scan")
            return
        if speed is not None and 0 <= speed < 150:
            self.moving = speed >= MOVING
            self.conductor.pace(EARSHOT / max(speed, 0.5))

    def _reconnecting(self, radio):
        """Whether the system needs this radio for itself: it has just lost its connection, and looks for it. Once
        that took too long, as on a drive away from home, the radio scans like any other."""
        connected, now = radio.connected, self.clock()
        if connected != radio.carried:
            radio.carried, radio.read_at = connected, -1e9
            radio.left_alone = None if connected else now + RECONNECT
        return radio.left_alone is not None and now < radio.left_alone

    def space(self, interface, seconds):
        self.spacing[interface] = seconds

    # One radio
    def _channels(self, radio, link):
        """What Linux lets this radio hear now. Read again when the country changes, and now and then anyway."""
        rules = self.events.rules
        if radio.seen_rules == rules and self.clock() - radio.read_at < 30:
            return
        if radio.wiphy < 0:
            raise OSError(errno.ENODEV, "Adapter unplugged")
        if self.keeper is not None:
            try:
                if self.keeper.hold(self.client, link):
                    rules = self.events.rules
            except OSError:
                self._note("Keeping the Wi-Fi country")
        found = nl80211.channels(link, radio.wiphy).get(radio.wiphy, {})
        radio.seen_rules, radio.read_at = rules, self.clock()
        radio.channels = found
        self.country = nl80211.country(link) or self.country
        only = radio.adapter.get("turbo_bands")
        wanted = {f: {"passive": info["passive"]} for f, info in found.items() if not info["off"] and
                  2400 < f < 7126 and (not only or band_of_freq(f) in only) and
                  (self.bands is None or band_of_freq(f) in self.bands)}
        duty = self._duty(radio)
        with self.lock:
            if radio.gone.is_set():
                return
            self.conductor.set_radio(radio.interface, wanted, duty, self.clock(),
                                     1.0 if radio.adapter.get("external") else BUILT_IN)
        radio.tunable = len(wanted)
        if not wanted:
            radio.error = "Linux allows this radio no channels"
        elif radio.error.startswith("Linux allows"):
            radio.error = ""

    def _run(self, radio, delay):
        try:
            link = self.link()
        except OSError as exc:
            radio.error = str(exc)[:80]
            return
        troubles = 0
        try:
            if delay and radio.gone.wait(delay):
                return
            while not radio.gone.is_set() and not self.stopped.is_set():
                try:
                    good = self._turn(radio, link)
                    troubles = 0 if good else troubles + 1
                except OSError as exc:
                    troubles += 1
                    radio.error = self._words(exc)
                    if not getattr(self.client, "alive", True):
                        self._reconnect()
                except Exception as exc:
                    troubles += 1
                    radio.error = "Scan failed (%s). Trying again." % type(exc).__name__
                    self._note("Wi-Fi scan on %s" % radio.interface)
                if troubles:
                    radio.gone.wait(min(3.0, 0.05 * 2 ** min(troubles, 6)))
                elif radio.part and (self.interval or self.spacing.get(radio.interface)):
                    # Quartermaster asks for a pause after each sweep of every channel. A slice is a part of one.
                    radio.rest((self.interval + self.spacing.get(radio.interface, 0.0)) * radio.part)
        finally:
            link.close()

    def _reconnect(self):
        """The service was restarted, by a package update say: carry on with the new one."""
        with self.lock:
            if self.connect is None or self.client.alive or self.clock() - self.tried < 1.0 or self.stopped.is_set():
                return
            self.tried = self.clock()
            try:
                self.client = self.connect()
            except OSError:
                pass

    @staticmethod
    def _note(what):
        from quartermaster.system import faults
        faults.note(what)

    @staticmethod
    def _words(exc):
        return {errno.ERFKILL: "Wi-Fi is switched off (airplane mode). Switch it on in system settings.",
                errno.ENODEV: "Adapter unplugged", errno.ENETDOWN: "Wi-Fi interface is off",
                }.get(exc.errno, (exc.strerror or str(exc))[:80])

    def _turn(self, radio, link):
        """One slice. True when the radio did its work."""
        radio.part = 0.0
        if self._reconnecting(radio):
            radio.gone.wait(0.25)
            return True
        self._pace()
        self._channels(radio, link)
        piece = self.conductor.next(radio.interface, self.clock())
        if piece is None:
            radio.gone.wait(0.05)
            return True
        index = radio.index
        token, began, mine = self.events.token(index), boottime(), True
        try:
            try:
                self.client.scan(radio.interface, piece.freqs, piece.passive,
                                 bool(radio.adapter.get("external")) and not radio.connected)
            except OSError as exc:
                if exc.errno != errno.ENETDOWN:
                    raise
                self.client.request("up", iface=radio.interface)
                self.client.scan(radio.interface, piece.freqs, piece.passive, False)
        except nl80211.Busy:
            mine = False                   # NetworkManager is scanning: take what it hears instead.
        except OSError as exc:
            # Only EINVAL is about the channels themselves. Anything else would fail for every channel.
            self.conductor.done(piece, self.clock(), ok=False, blame=exc.errno == errno.EINVAL)
            if exc.errno == errno.EINVAL:
                radio.read_at = -1e9
                return len(piece.freqs) > 1
            raise
        outcome = self.events.wait(index, token, min(MAX_WAIT, 3.0 + 0.4 * len(piece.freqs)), radio.gone)
        if outcome == "stopped":
            return True
        radio.part = len(piece.freqs) / max(1, radio.tunable)
        seconds = boottime() - began
        networks, near = nl80211.heard(link, index, began - 0.02)
        ok = mine and outcome in ("done", "lost")
        heard, new = self._count(networks)
        now = self.clock()
        self.conductor.done(piece, now, seconds, ok, heard, new, blame=False)
        if near:
            self.conductor.hint(self._unmet(near), now)
        radio.silent = radio.silent + 1 if outcome == "silent" else 0
        radio.outcome = {"done": "completed", "lost": "completed", "aborted": "aborted"}.get(outcome, "deadline") \
            if mine else "unverified"
        if ok:
            radio.sweeps += 1
            radio.seconds = seconds
            radio.error = ""
        elif not mine:
            radio.harvests += 1
        elif radio.silent >= GIVE_UP:
            radio.error = "Adapter does not answer. Unplug it and plug it in again."
        if self.performance is not None:
            self.performance.sweep(radio.adapter, seconds, ok, outcome=radio.outcome)
        if networks and not radio.gone.is_set():
            try:
                self.pending.put_nowait((networks, radio.adapter))
            except queue.Full:
                self.pending.put((networks, radio.adapter), timeout=5)
        return ok or not mine

    def _unmet(self, near):
        """{MHz: how many access points were named there that no radio has heard yet}."""
        found = {}
        with self.lock:
            for freq, bssid in near:
                if bssid not in self.known:
                    found[freq] = found.get(freq, 0) + 1
        return found

    def _count(self, networks):
        heard, new, now = {}, {}, self.clock()
        with self.lock:
            for net in networks:
                freq = net["frequency"]
                heard[freq] = heard.get(freq, 0) + 1
                if net["bssid"] not in self.known:
                    new[freq] = new.get(freq, 0) + 1
                    band = band_of_freq(freq)
                    self.counts[band] += 1
                    self.recent.append((now, band))
                self.known[net["bssid"]] = now
            if len(self.known) > 60000:
                for bssid in sorted(self.known, key=self.known.get)[:20000]:
                    del self.known[bssid]
        return heard, new

    def _deliver(self):
        while True:
            item = self.pending.get()
            if item is None:
                return
            networks, adapter = item
            now = boottime()
            try:
                for net in networks:
                    self.finish(net)
                    net["interface"] = adapter["interface"]
                    net["lag"] = max(0.0, now - net["heard_at"])
                self.sink(networks, adapter)
            except Exception:
                self._note("Wi-Fi results from %s" % adapter["interface"])

    def stop(self):
        with self.lock:
            self.stopped.set()
            for radio in self.radios.values():
                radio.gone.set()
            threads, self.threads = self.threads, []
        if self.events is not None:
            self.events.wake()
        until = time.monotonic() + 5
        for thread in threads:
            if thread.ident is not None:
                thread.join(max(0.1, until - time.monotonic()))
        if self.events is not None:
            self.events.stop()
        if self.deliverer is not None:
            self.pending.put(None)
            self.deliverer.join(20)
        if self.connect is not None:
            self.client.close()

    # What the screens show
    def status(self):
        rows = []
        for radio in list(self.radios.values()):
            bands = sorted({band_of_freq(f) for f, c in radio.channels.items() if not c["off"]}) or \
                radio.adapter.get("bands", [])
            rows.append({"interface": radio.interface, "method": "turbo", "sweeps": radio.sweeps,
                         "sweep_seconds": radio.seconds, "error": radio.error, "scan_outcome": radio.outcome,
                         "radio_health": {"rfkill": "", "admin_up": None}, "label": radio.adapter.get("label", ""),
                         "bands": bands, "active_policy": "auto", "active_bands": bands,
                         "scan_choice": radio.adapter.get("scan_choice", "auto")})
        return rows

    def survey(self):
        """Everything the live spectrum needs: each channel's age, load and who is on it, rates and the country."""
        now = self.clock()
        found = self.conductor.status(now)
        with self.lock:
            recent = [b for at, b in self.recent if now - at < 60]
            counts = dict(self.counts)
            off = {}
            for radio in self.radios.values():
                for freq, info in radio.channels.items():
                    if 2400 < freq < 7126:
                        off[freq] = off.get(freq, True) and info["off"]
        for name, entry in found["bands"].items():
            entry["found"] = counts[name]
            entry["per_minute"] = recent.count(name)
        found["country"] = self.country
        found["blocked"] = {name: sum(1 for f, dead in off.items() if dead and band_of_freq(f) == name)
                            for name in ("2.4", "5", "6")}
        return found
