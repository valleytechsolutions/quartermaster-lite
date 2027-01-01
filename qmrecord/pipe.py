"""LoRaPipe radios: a LoRa board (Heltec, RAK, T-Beam and others) running the LoRaPipe firmware that Kismet reads too.

Over USB such a board takes a few text commands and prints each packet it hears as `<clock>,RXLOG,<rssi>,<snr>,<hex>`.
Here it stands where a USB LoRa stick stands, so a wardrive and the LoRa screen listen with it like with any other
radio. It is only listened with: the commands are `ver`, `rxlog on|off` and `tempradio`, which sets what is received
and lapses by itself after five minutes.

A board is found by asking its serial port, and only after the GPS and the nodes had their look at the port.
"""

import math
from pathlib import Path
import re
import threading
import time

from quartermaster.lora import radios, sx1262, usbstick
from quartermaster.system import faults, hardware

KIND = "lorapipe"
OWNER = "lora"
LOOK_SECONDS = 2.0
SETTLED_SECONDS = 20.0      # by then the GPS and the nodes know whose port it is
TRIES = 2
RENEW_SECONDS = 240.0       # tempradio lapses after five minutes
APPLY_SECONDS = 2.1         # the firmware takes new settings two seconds after it answers
ANSWER_SECONDS = 1.2
# USB makers of LoRa boards and of the serial chips on them. TinyUSB boards send only while DTR is up.
TINYUSB = frozenset(("239a", "2886", "2e8a", "1915"))
VENDORS = TINYUSB | {"303a", "10c4", "1a86", "1209"}
_RX = re.compile(r"\d{1,12},RXLOG,(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?),([0-9a-fA-F]{2,510})")

usbstick.KINDS.setdefault(KIND, usbstick.Kind("LoRaPipe", False, 0, 0))


def packet_of(line):
    """(raw, rssi, snr, True) of a line with a packet, as the SX1262 driver gives one, or None."""
    match = _RX.fullmatch(line.decode("ascii", "replace").strip().rsplit("\r", 1)[-1].strip())
    if match is None or len(match[3]) % 2:
        return None
    rssi, snr = float(match[1]), float(match[2])
    if not (math.isfinite(rssi) and -200 <= rssi <= 20 and -40 <= snr <= 30):
        return None
    return bytes.fromhex(match[3]), int(round(rssi)), snr, True


def answer_of(line):
    """What follows "-> " in an answer, or None."""
    text = line.decode("ascii", "replace").strip()
    at = text.find("-> ")
    return text[at + 3:].strip() if at >= 0 else None


def tuning(profile):
    return "tempradio %.6f,%g,%d,%d,%02x,5" % (profile.frequency_hz / 1e6, profile.bandwidth_hz / 1e3,
                                               profile.spreading_factor, profile.coding_rate, profile.sync_word)


def open_port(path, tinyusb):
    import serial
    port = serial.Serial()
    port.port, port.baudrate, port.timeout, port.write_timeout = path, 115200, 0.05, 1.0
    port.exclusive = True
    port.dtr, port.rts = True, False    # never RTS up alone: that resets an ESP32
    port.open()
    if not tinyusb:
        port.dtr = False
    return port


class Console:
    """The board's command line."""

    def __init__(self, port, sleep=time.sleep):
        self.port, self.sleep, self.buffer = port, sleep, bytearray()

    def line(self, seconds):
        deadline = time.monotonic() + seconds
        while True:
            at = self.buffer.find(b"\n")
            if at >= 0:
                line = bytes(self.buffer[:at])
                del self.buffer[:at + 1]
                return line
            if len(self.buffer) > 1100:
                self.buffer.clear()
            if time.monotonic() >= deadline:
                return None
            self.buffer += self.port.read(max(1, min(getattr(self.port, "in_waiting", 0) or 0, 1024)))

    def ask(self, command, wanted, seconds=ANSWER_SECONDS):
        """Whether the board answered with what was wanted. Packets that come in between belong to neither setting."""
        self.port.write(command.encode("ascii") + b"\r\n")
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            line = self.line(deadline - time.monotonic())
            answer = answer_of(line) if line is not None else None
            if answer is not None and wanted in answer:
                return True
            if answer is not None and answer.lower().startswith(("error", "unknown")):
                return False
        return False

    def drain(self):
        self.buffer.clear()
        self.port.reset_input_buffer()


def is_pipe(port):
    """Only LoRaPipe knows rxlog. MeshCore's own command line, which it grew from, does not."""
    console = Console(port)
    port.write(b"\r\n")
    time.sleep(0.2)
    return console.ask("ver", "(Build:", 2.0) and console.ask("rxlog off", "rxlog off")


class Radio:
    """One LoRaPipe board, with the calls a listener makes on the SX1262 driver."""

    receive_only = True
    profile = None

    def __init__(self, path, tinyusb=False, opener=open_port, sleep=time.sleep):
        self.path, self.tinyusb, self.opener, self.sleep = path, tinyusb, opener, sleep
        self._port = self._console = None
        self._renew = 0.0

    def open(self, profile=None):
        if self._port is not None:
            return self
        try:
            self._port = self.opener(self.path, self.tinyusb)
        except ImportError:
            raise sx1262.RadioError(sx1262.MISSING) from None
        except PermissionError:
            raise sx1262.RadioError(sx1262.DENIED) from None
        except (OSError, ValueError) as exc:
            denied = "ermission" in str(exc)
            raise sx1262.RadioError(sx1262.DENIED if denied else sx1262.ABSENT) from None
        self._console = Console(self._port, self.sleep)
        try:
            self._tell("rxlog off", "rxlog off")
            if profile is not None:
                self.tune(profile)
        except BaseException:
            self.close()
            raise
        return self

    def _tell(self, command, wanted):
        try:
            # Once more: the first line can run into what the board was printing.
            if self._console.ask(command, wanted) or self._console.ask(command, wanted):
                return
        except OSError:
            pass
        raise sx1262.RadioError(sx1262.ABSENT)

    def tune(self, profile):
        self._tell("rxlog off", "rxlog off")
        self._tell(tuning(profile), "OK")
        self.sleep(APPLY_SECONDS)
        try:
            self._console.drain()
        except OSError:
            raise sx1262.RadioError(sx1262.ABSENT) from None
        self._tell("rxlog on", "rxlog on")
        self.profile, self._renew = profile, time.monotonic() + RENEW_SECONDS

    def receive(self, timeout, wait=None):
        if self.profile is not None and time.monotonic() >= self._renew:
            self.tune(self.profile)
        try:
            line = self._console.line(timeout)
        except OSError:
            raise sx1262.RadioError(sx1262.ABSENT) from None
        return packet_of(line) if line is not None else None

    def alive(self):
        if not Path(self.path).exists():
            raise sx1262.RadioError(sx1262.ABSENT)
        return True

    def transmit(self, *_):
        raise sx1262.TxRefused("receive only")

    def close(self):
        port, self._port, self._console, self.profile = self._port, None, None, None
        if port is not None:
            try:
                port.write(b"rxlog off\r\n")
                port.flush()
            except OSError:
                pass
            finally:
                port.close()


class Finder(threading.Thread):
    """Asks each new serial port that may be a LoRa board whether it runs LoRaPipe. A board that does stays ours
    until it is unplugged, so that nothing else opens it."""

    def __init__(self, wanted=lambda: True, nodes=None, gps_source=lambda: "", opener=open_port, sys_tty=None,
                 clock=time.monotonic, dev="/dev/"):
        super().__init__(daemon=True, name="lorapipe")
        self.wanted, self.nodes, self.gps_source, self.opener = wanted, nodes, gps_source, opener
        self.sys_tty, self.clock, self.dev = Path(sys_tty or hardware.SYS_TTY), clock, dev
        self.seen = {}              # path: [bus and address, first seen, times asked]
        self.found = {}             # path: stick
        self._ended = threading.Event()

    def _usb(self, name):
        """(bus, address, vendor, product name, serial) of what is plugged in, or None."""
        usb = hardware._usb_parent(self.sys_tty / name / "device")
        if usb is None:
            return None
        read = hardware._read
        try:
            bus, address = int(read(usb / "busnum")), int(read(usb / "devnum"))
        except ValueError:
            return None
        return bus, address, read(usb / "idVendor").lower(), read(usb / "product")[:64], read(usb / "serial")[:32]

    def sticks(self):
        """The boards known to run LoRaPipe and still plugged in."""
        out = []
        for path, stick in list(self.found.items()):
            usb = self._usb(path.rsplit("/", 1)[-1])
            if usb is not None and usb[:2] == (stick.bus, stick.address):
                out.append(stick)
        return out

    def look(self):
        present = {}
        for name in hardware.usb_serial_names(self.sys_tty):
            usb = self._usb(name)
            if usb is not None and usb[2] in VENDORS:
                present[self.dev + name] = usb
        wanted = self.wanted()
        for path, stick in list(self.found.items()):
            if not wanted or path not in present or present[path][:2] != (stick.bus, stick.address):
                del self.found[path]
                self.seen.pop(path, None)
                hardware.let_go_port(path, OWNER)
        if not wanted:
            return
        now = self.clock()
        for path in [path for path in self.seen if path not in present]:
            del self.seen[path]
        for path, usb in present.items():
            entry = self.seen.get(path)
            if entry is None or entry[0] != usb[:2]:
                entry = self.seen[path] = [usb[:2], now, 0]
            if path not in self.found and entry[2] < TRIES and self._free(path, entry[1], now):
                self._ask(path, usb, entry)

    def _free(self, path, since, now):
        if hardware.port_holder(path) is not None or hardware.port_mark(path) in ("gps", "node", "dragon") or \
                self.gps_source() == path:
            return False
        return now - since >= SETTLED_SECONDS

    def _ask(self, path, usb, entry):
        if not hardware.hold_port(path, OWNER):
            return
        entry[2] += 1
        ours = False
        try:
            port = self.opener(path, usb[2] in TINYUSB)
            try:
                ours = is_pipe(port)
            finally:
                port.close()
        except (OSError, ValueError, ImportError):
            pass
        finally:
            if ours:
                self.found[path] = usbstick.Stick(path, usb[0], usb[1], usb[3], usb[4], KIND)
            else:
                hardware.let_go_port(path, OWNER)

    def run(self):
        while not self._ended.wait(LOOK_SECONDS):
            try:
                self.look()
            except Exception:
                faults.note("Looking for a LoRaPipe radio")

    def stop(self):
        self._ended.set()
        if self.ident is not None:
            self.join(5)
        for path in list(self.found):
            hardware.let_go_port(path, OWNER)


class Radios(radios.Lora):
    """The LoRa radios of Quartermaster, and LoRaPipe boards after them."""

    _OWN = radios.Lora._OWN | {"finder", "opener"}

    def __init__(self, cap, find=None, radio_class=None, opener=open_port, **options):
        self.finder, self.opener = None, opener
        find, radio_class = find or usbstick.find, radio_class or usbstick.UsbRadio
        super().__init__(cap, find=lambda: find() + (self.finder.sticks() if self.finder is not None else []),
                         radio_class=lambda stick: self._pipe(stick) if stick.kind == KIND else radio_class(stick),
                         **options)

    def _pipe(self, stick):
        finder = self.finder
        usb = finder._usb(stick.port.rsplit("/", 1)[-1]) if finder is not None else None
        return Radio(stick.port, usb is not None and usb[2] in TINYUSB, opener=self.opener)

    @property
    def receive_only(self):
        """A LoRaPipe board never sends."""
        if self.kind == "stick":
            return getattr(self.stick or self._last_stick, "kind", "") == KIND
        return bool(getattr(self.cap, "receive_only", False))

    def watch(self, **options):
        if self.finder is None:
            self.finder = Finder(opener=self.opener, **options)
            self.finder.start()

    def unwatch(self):
        if self.finder is not None:
            self.finder.stop()
