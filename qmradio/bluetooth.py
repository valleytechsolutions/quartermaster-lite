"""Bluetooth without gaps.

BlueZ looks for devices about half of the time and keeps a list of all it ever met, which the app then reads whole
every second. Here the controller listens all of the time and every advertisement arrives by itself: the strongest
one of each device in each read is handed on, with the moment it was heard. A second controller, such as the one
inside an ALFA tri-band adapter, adds classic Bluetooth and long range (coded) advertisements. BlueZ remains the way
when the scan service is not installed.
"""

import select
import struct
import threading
import time

LE_META, LEGACY, EXTENDED = 0x3E, 0x02, 0x0D
INQUIRY_RESULT, INQUIRY_RSSI, INQUIRY_EXTENDED = 0x02, 0x22, 0x2F
BASE = "%s-0000-1000-8000-00805f9b34fb"
SILENT = 6.0                 # seconds without one advertisement before listening is started again
MAX_WAITING = 20000


def address(raw):
    return raw[::-1].hex(":").upper()


def _uuid(raw):
    if len(raw) == 2:
        return BASE % ("0000" + raw[::-1].hex())
    if len(raw) == 4:
        return BASE % raw[::-1].hex()
    text = raw[::-1].hex()
    return "-".join((text[:8], text[8:12], text[12:16], text[16:20], text[20:]))


def advertisement(raw, into=None):
    """Names, services and makers in advertising data. Lengths come from the air, so each is checked."""
    found = into if into is not None else {"name": "", "uuids": [], "manufacturer": {}, "service_data": {},
                                           "tx_power": None, "appearance": None}
    at = 0
    while at + 1 < len(raw):
        size = raw[at]
        if size == 0 or at + 1 + size > len(raw):
            break
        kind, body = raw[at + 1], raw[at + 2:at + 1 + size]
        at += 1 + size
        if kind in (8, 9) and body and (kind == 9 or not found["name"]):
            found["name"] = body.split(b"\0")[0].decode("utf-8", "replace")
        elif kind in (2, 3, 4, 5, 6, 7):
            width = 2 if kind < 4 else 4 if kind < 6 else 16
            for n in range(0, len(body) - width + 1, width):
                uuid = _uuid(body[n:n + width])
                if uuid not in found["uuids"]:
                    found["uuids"].append(uuid)
        elif kind == 0xFF and len(body) >= 2:
            found["manufacturer"][struct.unpack_from("<H", body)[0]] = bytes(body[2:])
        elif kind in (0x16, 0x20, 0x21):
            width = {0x16: 2, 0x20: 4, 0x21: 16}[kind]
            if len(body) >= width:
                found["service_data"][_uuid(body[:width])] = bytes(body[width:])
        elif kind == 0x0A and len(body) == 1:
            found["tx_power"] = struct.unpack("b", body)[0]
        elif kind == 0x19 and len(body) == 2:
            found["appearance"] = struct.unpack("<H", body)[0]
    return found


def reports(packet):
    """(address, address type, RSSI or None, classic, data) of each device in one HCI event packet."""
    found = []
    if len(packet) < 4 or packet[0] != 4:
        return found
    event, body = packet[1], packet[3:3 + packet[2]]
    try:
        if event == LE_META and body[0] == LEGACY:
            at = 2
            for _ in range(body[1]):
                kind, size = body[at + 1], body[at + 8]
                data = body[at + 9:at + 9 + size]
                rssi = struct.unpack_from("b", body, at + 9 + size)[0]
                found.append((address(body[at + 2:at + 8]), kind & 1, None if rssi == 127 else rssi, False, data))
                at += 10 + size
        elif event == LE_META and body[0] == EXTENDED:
            at = 2
            for _ in range(body[1]):
                kind, rssi, size = body[at + 2], struct.unpack_from("b", body, at + 13)[0], body[at + 23]
                if kind != 0xFF:          # an anonymous advertisement names no device
                    found.append((address(body[at + 3:at + 9]), kind & 1, None if rssi == 127 else rssi, False,
                                  body[at + 24:at + 24 + size]))
                at += 24 + size
        elif event == INQUIRY_EXTENDED:
            found.append((address(body[1:7]), 0, struct.unpack_from("b", body, 14)[0], True, body[15:]))
        elif event == INQUIRY_RSSI and body[0] and (len(body) - 1) // body[0] >= 14:
            width = (len(body) - 1) // body[0]
            for n in range(body[0]):
                row = body[1 + n * width:1 + (n + 1) * width]
                found.append((address(row[:6]), 0, struct.unpack_from("b", row, 13)[0], True, b""))
    except (IndexError, struct.error):
        pass
    return found


class Heard:
    """What arrived since the last read, one entry a device: its strongest moment, and all it said of itself."""

    def __init__(self):
        self.lock = threading.Lock()
        self.devices = {}
        self.names = {}
        self.packets = 0

    def add(self, packet, now):
        found = reports(packet)
        if not found:
            return
        with self.lock:
            self.packets += len(found)
            for mac, kind, rssi, classic, data in found:
                entry = self.devices.get(mac)
                if entry is None:
                    if rssi is None or len(self.devices) >= MAX_WAITING:
                        continue
                    entry = self.devices[mac] = dict(advertisement(b""), address=mac, address_type=kind, rssi=rssi,
                                                     classic=classic, heard_at=now)
                elif rssi is not None and rssi > entry["rssi"]:
                    entry["rssi"], entry["heard_at"] = rssi, now
                advertisement(data, entry)

    def take(self):
        with self.lock:
            found, self.devices = self.devices, {}
        for mac, entry in found.items():
            # A name comes in a scan answer now and then. Once known it belongs to every later sighting.
            if entry["name"]:
                if len(self.names) > MAX_WAITING:
                    self.names.clear()
                self.names[mac] = entry["name"]
            else:
                entry["name"] = self.names.get(mac, "")
        return found


class TurboBluetooth:
    """In the place of Quartermaster's BleScanner: scan(), observed(), recovery_status() and close()."""

    name = "BLE"

    def __init__(self, connect, controllers, fallback=None, active=lambda: True, clock=time.monotonic):
        """connect() opens the scan service; controllers() names the hci devices to use, the best for LE first."""
        self.connect, self.controllers, self.active, self.clock = connect, controllers, active, clock
        self.fallback, self.using_fallback = fallback, False
        self.lock = threading.Lock()
        self.client, self.open, self.heard = None, {}, Heard()
        self.last, self.looked = {}, -1e9
        self.error, self.restarts, self.failures = "", 0, 0
        self.wake = threading.Event()
        self.closed = False
        self.thread = None
        self.rate, self._counted = 0.0, (clock(), 0)

    def _start(self):
        """Listen on every controller there is. Called again when one is plugged in or falls silent."""
        names = self.controllers()
        if not names:
            raise OSError("No Bluetooth adapter found")
        if self.client is None or not self.client.alive:
            self._drop()
            self.client = self.connect()
        numbers = [int(name[3:]) for name in names]
        plan = {number: (place > 0, place > 0) for place, number in enumerate(numbers)}
        for number in [n for n, (_, settings) in self.open.items() if plan.get(n) != settings]:
            self.open.pop(number)[0].close()
            self.client.request("quiet", hci=number)
        trouble = None
        for number, settings in plan.items():
            if number in self.open:
                continue
            try:
                extended, sock = self.client.listen(number, *settings)
            except OSError as exc:
                trouble = exc
                continue
            sock.setblocking(False)
            self.open[number] = (sock, settings)
            self.last[number] = self.clock()
        if not self.open:
            raise trouble or OSError("Bluetooth did not start")
        if self.thread is None:
            self.thread = threading.Thread(target=self._read, daemon=True, name="bluetooth")
            self.thread.start()

    def _read(self):
        while not self.closed:
            socks = {sock: number for number, (sock, _) in list(self.open.items())}
            if not socks:
                self.wake.wait(0.2)
                self.wake.clear()
                continue
            try:
                ready, _, _ = select.select(list(socks), [], [], 0.3)
            except (OSError, ValueError):
                time.sleep(0.05)          # one was closed while it was being watched
                continue
            for sock in ready:
                number = socks[sock]
                try:
                    for _ in range(200):
                        packet = sock.recv(300)
                        if not packet:
                            raise OSError("controller gone")
                        self.heard.add(packet, time.monotonic())
                        self.last[number] = self.clock()
                except BlockingIOError:
                    pass
                except OSError:
                    with self.lock:
                        if self.open.get(number, (None,))[0] is sock:
                            del self.open[number]
                            self.looked = -1e9
                    sock.close()

    def _tend(self):
        now = self.clock()
        if now - self.looked >= 4.0:
            self.looked = now
            self._start()
        for number in list(self.open):
            quiet = now - self.last.get(number, now)
            # The second controller listens for rarer things, so its silence means less.
            if quiet > SILENT * (1 if not self.open[number][1][0] else 10):
                self.last[number] = now
                self.restarts += 1
                try:
                    self.client.request("again", hci=number)
                except OSError:
                    sock, _ = self.open.pop(number)
                    sock.close()
                    self.looked = -1e9

    def scan(self):
        from quartermaster.radio.wifi import ScanUnavailable
        if self.using_fallback:
            return self._older()
        try:
            with self.lock:
                if self.closed or not self.active():
                    return []
                self._tend()
            self.error, self.failures = "", 0
        except OSError as exc:
            self.error = str(exc.strerror or exc)
            self.failures += 1
            if self.fallback is not None and self.failures >= 2:
                with self.lock:
                    self._drop()
                self.using_fallback = True
                return self._older()
            raise ScanUnavailable(self.error) from exc
        now = time.monotonic()
        at, count = self._counted
        if now - at >= 2.0:
            self.rate = (self.heard.packets - count) / (now - at)
            self._counted = (now, self.heard.packets)
        found = []
        for entry in self.heard.take().values():
            entry["lag"] = max(0.0, now - entry.pop("heard_at"))
            found.append(entry)
        return found

    def _older(self):
        older = self.fallback = self.fallback() if callable(self.fallback) else self.fallback
        return (getattr(older, "iter_scan", None) or older.scan)()

    def observed(self):
        if self.using_fallback and hasattr(self.fallback, "observed"):
            self.fallback.observed()

    def recovery_status(self):
        if self.using_fallback and hasattr(self.fallback, "recovery_status"):
            return self.fallback.recovery_status()
        return None

    def survey(self):
        return {"mode": "bluez" if self.using_fallback else "direct", "rate": self.rate, "radios": len(self.open),
                "classic": any(settings[0] for _, settings in self.open.values()), "error": self.error}

    def _drop(self):
        for sock, _ in self.open.values():
            sock.close()
        self.open.clear()
        client, self.client = self.client, None
        if client is not None:
            client.close()               # the service stops listening when its client leaves

    def close(self):
        self.closed = True
        self.wake.set()
        if self.thread is not None:
            self.thread.join(2)
        with self.lock:
            self._drop()
        if self.using_fallback and not callable(self.fallback):
            self.fallback.close()
