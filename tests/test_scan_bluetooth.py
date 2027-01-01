"""Advertisements straight from the controller, whatever the air puts in them."""

import errno
import random
import socket
import struct
import threading
import time

import pytest

from qmradio import bluetooth
from qmradio.bluetooth import TurboBluetooth, advertisement, reports
from quartermaster.radio.wifi import ScanUnavailable

MAC, RAW = "C0:11:22:33:44:55", bytes.fromhex("5544332211c0")


def part(kind, body):
    return bytes((len(body) + 1, kind)) + body


NAME = part(9, b"Lamp")


def event(code, body):
    return bytes((4, code, len(body))) + body


def legacy(*rows):
    return event(0x3E, bytes((2, len(rows))) + b"".join(
        bytes((0, kind)) + raw + bytes((len(data),)) + data + struct.pack("b", rssi) for raw, kind, rssi, data in rows))


def extended(*rows):
    return event(0x3E, bytes((13, len(rows))) + b"".join(
        b"\x10\x00" + bytes((kind,)) + raw + b"\x01\x00\xff\x7f" + struct.pack("b", rssi) + b"\0" * 9 +
        bytes((len(data),)) + data for raw, kind, rssi, data in rows))


def test_an_advertisement():
    found = advertisement(part(8, b"La") + NAME + part(3, b"\x0f\x18\x0a\x18\x0f\x18") + part(0xFF, b"\x4c\x00\x10\x05") +
                          part(0x16, b"\xaa\xfe\x01\x02") + part(0x0A, b"\xf4") + part(0x19, b"\xc1\x03"))
    battery = "0000180f-0000-1000-8000-00805f9b34fb"
    assert found == {"name": "Lamp", "uuids": [battery, battery.replace("180f", "180a")], "manufacturer": {0x4C: b"\x10\x05"},
                     "service_data": {battery.replace("180f", "feaa"): b"\x01\x02"}, "tx_power": -12, "appearance": 961}


def test_long_uuids_and_a_short_name_after_the_whole_one():
    raw = bytes(range(16))
    found = advertisement(part(7, raw) + part(5, b"\x01\x02\x03\x04") + NAME + part(8, b"La"))
    assert found["uuids"] == ["0f0e0d0c-0b0a-0908-0706-050403020100", "04030201-0000-1000-8000-00805f9b34fb"]
    assert found["name"] == "Lamp"


def test_lengths_from_the_air_are_not_believed():
    rng, whole = random.Random(7), NAME + part(3, b"\x0f\x18") + part(0xFF, b"\x4c\x00\x10")
    for end in range(len(whole)):
        advertisement(whole[:end])
    for _ in range(1000):
        raw = rng.randbytes(rng.randrange(40))
        advertisement(raw)
        for head in (b"\x04\x3e\xff\x02", b"\x04\x3e\xff\x0d", b"\x04\x2f\xff", b"\x04\x22\xff", b""):
            reports(head + raw)
    assert advertisement(NAME + b"\xff\x09x")["name"] == "Lamp"
    assert advertisement(b"\x00" + NAME)["name"] == ""


@pytest.mark.parametrize("make", [legacy, extended])
def test_reports_of_both_kinds(make):
    other = bytes(6)
    packet = make((RAW, 1, -60, NAME), (other, 0, 127, b""))
    assert reports(packet) == [(MAC, 1, -60, False, NAME), ("00:00:00:00:00:00", 0, None, False, b"")]


@pytest.mark.parametrize("make", [legacy, extended])
def test_cut_reports_keep_what_came_whole(make):
    packet = make((RAW, 1, -60, NAME), (RAW[::-1], 1, -70, NAME))
    first = len(make((RAW, 1, -60, NAME)))
    for end in range(len(packet)):
        found = reports(packet[:end])
        assert len(found) <= 2
        assert not found or found[0][:4] == (MAC, 1, -60, False)
        assert end < first or found[0][4] == NAME


def test_an_anonymous_advertisement_names_nobody():
    assert reports(extended((bytes(6), 0xFF, -50, b""), (RAW, 1, -60, b""))) == [(MAC, 1, -60, False, b"")]


def test_classic_devices():
    inquiry = b"\x01" + RAW + bytes(7)
    assert reports(event(0x2F, inquiry + b"\xc4" + NAME)) == [(MAC, 0, -60, True, NAME)]
    assert reports(event(0x22, inquiry + b"\xc4")) == [(MAC, 0, -60, True, b"")]
    assert reports(event(0x0E, b"\x01\x0c\x20\x00")) == reports(b"") == reports(b"\x01\x3e\x02\x02\x01") == []


def test_one_entry_a_device_at_its_strongest():
    heard = bluetooth.Heard()
    heard.add(legacy((RAW, 1, -70, b"")), 1.0)
    heard.add(legacy((RAW, 1, -50, NAME)), 2.0)
    heard.add(legacy((RAW, 1, -80, part(3, b"\x0f\x18"))), 3.0)
    entry = heard.take()[MAC]
    assert (entry["rssi"], entry["heard_at"], entry["name"], len(entry["uuids"])) == (-50, 2.0, "Lamp", 1)
    assert heard.take() == {} and heard.packets == 3
    heard.add(legacy((RAW, 1, -70, b"")), 4.0)
    assert heard.take()[MAC]["name"] == "Lamp", "a name once known stays"


class Service:
    alive, refuses = True, ()

    def __init__(self):
        self.far, self.asked, self.closed = {}, [], False

    def listen(self, number, classic, long_range):
        self.asked.append((number, classic, long_range))
        if number in self.refuses:
            raise OSError(errno.EPERM, "Listening refused")
        near, self.far[number] = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        return True, near

    def request(self, command, **values):
        self.asked.append((command, values["hci"]))

    def close(self):
        self.closed = True


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


def until(ready):
    end = time.monotonic() + 3
    while not ready():
        assert time.monotonic() < end, "took too long"
        time.sleep(.002)


def scanner(service, *names, **extra):
    return TurboBluetooth(lambda: service, lambda: list(names), clock=extra.setdefault("clock", Clock()),
                          **{k: v for k, v in extra.items() if k != "clock"})


def test_what_the_controller_hears_is_handed_on():
    service = Service()
    ears = scanner(service, "hci1", "hci0")
    assert ears.scan() == []
    assert service.asked == [(1, False, False), (0, True, True)], "only the second looks for classic and long range"
    service.far[1].send(legacy((RAW, 1, -60, NAME)))
    until(lambda: ears.heard.packets)
    device, = ears.scan()
    assert device["address"] == MAC and device["name"] == "Lamp" and 0 <= device["lag"] < 3 and "heard_at" not in device
    assert {k: v for k, v in ears.survey().items() if k != "rate"} == {"mode": "direct", "radios": 2, "classic": True, "error": ""}
    ears.close()
    assert service.closed and ears.scan() == [] and "bluetooth" not in {t.name for t in threading.enumerate()}


def test_a_silent_controller_is_started_again():
    service, clock = Service(), Clock()
    ears = scanner(service, "hci0", clock=clock)
    ears.scan()
    clock.now += bluetooth.SILENT + 1
    ears.scan()
    assert service.asked[-1] == ("again", 0) and ears.restarts == 1
    ears.close()


def test_a_controller_pulled_out_is_opened_when_it_is_back():
    service = Service()
    ears = scanner(service, "hci0")
    ears.scan()
    service.far.pop(0).close()
    until(lambda: not ears.open)
    ears.scan()
    assert 0 in ears.open and service.asked == [(0, False, False)] * 2
    ears.close()


class Older:
    closed = watched = False

    def scan(self):
        return ["older"]

    def observed(self):
        self.watched = True

    def recovery_status(self):
        return "fine"

    def close(self):
        self.closed = True


def test_refused_listening_falls_back_to_the_older_scanner():
    service, clock, older = Service(), Clock(), Older()
    service.refuses = (0,)
    ears = scanner(service, "hci0", clock=clock, fallback=lambda: older)
    with pytest.raises(ScanUnavailable, match="Listening refused"):
        ears.scan()
    assert ears.survey()["error"] == "Listening refused" and ears.recovery_status() is None
    clock.now += 5
    assert ears.scan() == ears.scan() == ["older"]
    ears.observed()
    assert service.closed and older.watched and ears.recovery_status() == "fine" and ears.survey()["mode"] == "bluez"
    ears.close()
    assert older.closed


def test_without_an_older_scanner_it_keeps_saying_why():
    clock = Clock()
    ears = scanner(Service(), clock=clock)
    for _ in range(3):
        with pytest.raises(ScanUnavailable, match="No Bluetooth adapter found"):
            ears.scan()
        clock.now += 5
    ears.close()


def test_one_refusing_controller_does_not_stop_the_other():
    service = Service()
    service.refuses = (0,)
    ears = scanner(service, "hci0", "hci1")
    assert ears.scan() == [] and set(ears.open) == {1}
    ears.close()


def test_nothing_is_opened_after_the_drive_ended():
    service = Service()
    ears = scanner(service, "hci0", active=lambda: False)
    assert ears.scan() == [] and service.asked == []
    ears.close()
