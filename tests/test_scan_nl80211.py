"""The Wi-Fi messages of Linux, packed and read without a radio."""

import errno
import random
import struct

import pytest

from qmradio import nl80211
from qmradio.nl80211 import attr, u32

FAMILY = 28


def message(*attrs, kind=FAMILY, seq=1, command=0):
    body = struct.pack("BBH", command, 1, 0) + b"".join(attrs)
    return struct.pack("IHHII", 16 + len(body), kind, 0, seq, 0) + body + b"\0" * (-len(body) % 4)


def answer(code, kind=nl80211.ERROR, seq=1):
    return struct.pack("IHHIIi", 20, kind, 0, seq, 0, -code)


def dumped(*attrs):
    data = message(*attrs)
    return data, 20, len(data)


def element(kind, body):
    return bytes((kind, len(body))) + body


def bss(bssid="02:00:00:00:00:01", freq=2412, at=100.0, ies=b"", dbm=-50, capability=0x11, seen_ms=None, beacon=None):
    parts = [attr(nl80211.B_BSSID, bytes.fromhex(bssid.replace(":", ""))), attr(nl80211.B_FREQ, u32(freq)),
             attr(nl80211.B_CAPABILITY, struct.pack("H", capability)), attr(nl80211.B_IES, ies),
             attr(nl80211.B_MBM, struct.pack("i", dbm * 100))]
    if at is not None:
        parts.append(attr(nl80211.B_BOOTTIME, struct.pack("Q", int(at * 1e9))))
    if seen_ms is not None:
        parts.append(attr(nl80211.B_SEEN_MS, u32(seen_ms)))
    if beacon is not None:
        parts.append(attr(nl80211.B_BEACON_IES, beacon))
    return attr(nl80211.A_IFINDEX, u32(3)) + attr(nl80211.A_BSS, b"".join(parts))


def wiphy(number, freqs):
    """freqs: {MHz: kinds of the flags Linux set on it}"""
    rows = b"".join(attr(n, attr(1, u32(f)) + b"".join(attr(k) for k in flags)) for n, (f, flags) in enumerate(freqs.items()))
    return attr(nl80211.A_WIPHY, u32(number)) + attr(nl80211.A_BANDS, attr(0, attr(1, rows)))


def report(operating, channel, count=1, size=1):
    return struct.pack("<HBB", (count - 1) << 4 | size << 8, operating, channel) + b"\xff" * count * size


class Link:
    """Answers a dump with what it was given."""

    def __init__(self, *answers):
        self.answers = answers

    def dump(self, command, *attrs):
        yield from self.answers


class Sock:
    def __init__(self, *packets, flags=0):
        self.packets, self.sent, self.flags = list(packets), [], flags

    def send(self, data):
        self.sent.append(data)

    def settimeout(self, seconds):
        pass

    def recv(self, size):
        found = self.packets.pop(0)
        if isinstance(found, Exception):
            raise found
        return found

    def recvmsg(self, size):
        return self.recv(size), [], self.flags, None


def netlink(*packets, **extra):
    link = nl80211.Netlink.__new__(nl80211.Netlink)
    link.sock, link.seq, link.family = Sock(*packets, **extra), 0, FAMILY
    return link


def test_attributes_come_back_as_they_were_packed():
    data = attr(3, u32(7)) + attr(33, b"DE\0") + attr(0x8000 | 44, b"") + attr(5, b"x")
    assert len(data) % 4 == 0
    assert [(k, data[a:b]) for k, a, b in nl80211.attributes(data)] == [(3, u32(7)), (33, b"DE\0"), (44, b""), (5, b"x")]


@pytest.mark.parametrize("bad", [b"", b"\x01", struct.pack("HH", 0, 1), struct.pack("HH", 3, 1), struct.pack("HH", 400, 1)])
def test_a_wrong_length_ends_the_list(bad):
    good = attr(1, b"abcd")
    assert len(list(nl80211.attributes(good + bad))) == 1
    assert list(nl80211.messages(bad)) == []


def test_messages_are_split_and_a_cut_one_is_left_out():
    data = message(attr(1, b"a")) + message(attr(2, b"bcd"), seq=2)
    assert [seq for _, seq, _, _ in nl80211.messages(data)] == [1, 2]
    assert [seq for _, seq, _, _ in nl80211.messages(data[:-1])] == [1]


def test_trigger_asks_for_the_channels_and_by_name_only_when_active():
    link = netlink(answer(0), answer(0, seq=2))
    nl80211.trigger(link, 3, [2412, 5180], flush=True)
    nl80211.trigger(link, 3, [5260], passive=True)
    sent = [{k: data[a:b] for k, a, b in nl80211.attributes(data, 20)} for data in link.sock.sent]
    assert sent[0][nl80211.A_IFINDEX] == u32(3)
    freqs = sent[0][nl80211.A_FREQS]
    assert [struct.unpack("I", freqs[a:b])[0] for _, a, b in nl80211.attributes(freqs)] == [2412, 5180]
    assert nl80211.A_SSIDS in sent[0] and nl80211.A_SCAN_FLAGS in sent[0]
    assert nl80211.A_SSIDS not in sent[1] and nl80211.A_SCAN_FLAGS not in sent[1]


def test_busy_and_other_refusals_are_told_apart():
    with pytest.raises(nl80211.Busy):
        netlink(answer(errno.EBUSY)).request(nl80211.TRIGGER)
    with pytest.raises(OSError) as caught:
        netlink(answer(errno.EINVAL)).request(nl80211.TRIGGER)
    assert caught.value.errno == errno.EINVAL and not isinstance(caught.value, nl80211.Busy)


def test_an_answer_to_an_older_request_is_not_taken():
    link = netlink(answer(errno.EBUSY, seq=9) + answer(0))
    link.request(nl80211.TRIGGER)
    link = netlink(message(attr(1, u32(1)), seq=9) + message(attr(1, u32(2))), answer(0, nl80211.DONE))
    assert [data[a + 4:b] for data, a, b in link.dump(nl80211.GET_SCAN)] == [u32(2)]


def test_events_name_the_interface_and_admit_when_some_were_lost():
    data = message(attr(nl80211.A_IFINDEX, u32(4)), command=nl80211.RESULTS) + message(command=nl80211.REG_CHANGE)
    assert netlink(data).events(0) == [(nl80211.RESULTS, 4), (nl80211.REG_CHANGE, None)]
    assert netlink(TimeoutError()).events(0) == []
    assert netlink(OSError(errno.ENOBUFS, "")).events(0) == [(None, None)]
    assert netlink(data, flags=nl80211.socket.MSG_TRUNC).events(0) == [(None, None)]


RSN = b"\x01\x00" + b"\x00\x0f\xac\x04" + b"\x01\x00\x00\x0f\xac\x04" + b"\x02\x00\x00\x0f\xac\x02\x00\x0f\xac\x08" + b"\x00\x00"
WPA = b"\x00\x50\xf2\x01" + b"\x01\x00" + b"\x00\x50\xf2\x02" + b"\x01\x00\x00\x50\xf2\x02" + b"\x01\x00\x00\x50\xf2\x02"
FRAME = element(0, "Café".encode()) + element(3, b"\x06") + element(48, RSN) + element(201, report(131, 37)) + \
    element(221, WPA) + element(221, b"\x00\x50\xf2\x04\x10")


def test_elements_of_a_beacon():
    net, near, channel = nl80211.elements(FRAME)
    assert net["ssid"] == "Café" and not net["hidden"] and net["wps"]
    assert net["rsn"] == {"pairwise": ["CCMP"], "auth": ["PSK", "SAE"]}
    assert net["wpa"] == {"pairwise": ["TKIP"], "auth": ["PSK"]}
    assert near == {(6135, "")} and channel == 6


@pytest.mark.parametrize("name", [b"", b"\0" * 8])
def test_a_hidden_name_is_empty(name):
    net, _, _ = nl80211.elements(element(0, name))
    assert net["hidden"] and net["ssid"] == ""


def test_an_unknown_suite_keeps_its_number():
    body = RSN.replace(b"\x00\x0f\xac\x08", b"\x00\x11\x22\x63")
    assert nl80211.elements(element(48, body))[0]["rsn"]["auth"] == ["PSK", "00-11-22:99"]


def test_cut_or_random_elements_do_not_raise():
    rng = random.Random(3)
    for end in range(len(FRAME)):
        nl80211.elements(FRAME[:end])
    for size in range(len(RSN)):
        nl80211.elements(element(48, RSN[:size]) + element(221, WPA[:size]))
    for _ in range(500):
        raw = rng.randbytes(rng.randrange(80))
        nl80211.neighbours(raw)
        for kind in (0, 3, 48, 201, 221):
            nl80211.elements(element(kind, raw) + raw)


def test_neighbours_are_the_6_ghz_ones():
    assert nl80211.neighbours(report(131, 1)) == {(5955, "")}
    assert nl80211.neighbours(report(136, 2)) == {(5935, "")}
    assert nl80211.neighbours(report(81, 6)) == set()
    assert nl80211.neighbours(report(131, 255)) == set()
    assert nl80211.neighbours(report(115, 36, count=3, size=13) + report(134, 233, count=2, size=9)) == \
        {(7115, "FF:FF:FF:FF:FF:FF")}
    assert nl80211.neighbours(report(131, 5) + report(131, 9)[:3]) == {(5975, "")}
    two = struct.pack("<HBB", 1 << 4 | 13 << 8, 131, 37) + b"".join(
        b"\0" + bytes((2, 0, 0, 0, 0, n)) + b"\1\2\3\4\0\0" for n in (1, 2))
    assert nl80211.neighbours(two) == {(6135, "02:00:00:00:00:01"), (6135, "02:00:00:00:00:02")}


def test_heard_skips_what_is_older_than_the_scan():
    link = Link(dumped(bss("02:00:00:00:00:01", at=99.9)), dumped(bss("02:00:00:00:00:02", at=100.5)),
                dumped(bss("02:00:00:00:00:03", at=None, seen_ms=5000)), dumped(bss("02:00:00:00:00:04", at=None, seen_ms=200)))
    networks, _ = nl80211.heard(link, 3, 100.0, now=101.0)
    assert [n["bssid"][-2:] for n in networks] == ["02", "04"]
    assert networks[0]["last_seen_ms"] == 500 and networks[1]["heard_at"] == pytest.approx(100.8)


def test_heard_reads_a_network_and_where_it_points():
    found, near = nl80211.heard(Link(dumped(bss("aa:bb:cc:00:11:22", 5180, ies=FRAME, dbm=-61,
                                                beacon=element(201, report(131, 5))))), 3, 100.0, now=100.0)
    net, = found
    assert (net["bssid"], net["frequency"], net["rssi"]) == ("AA:BB:CC:00:11:22", 5180, -61.0)
    assert net["privacy"] and not net["ibss"] and net["ssid"] == "Café"
    assert near == {(6135, ""), (5975, "")}


def test_heard_leaves_out_an_entry_without_an_address_or_cut_short():
    assert nl80211.heard(Link(dumped(attr(nl80211.A_BSS, attr(nl80211.B_FREQ, u32(2412))))), 3, 0, now=1) == ([], set())
    data, start, end = dumped(bss(ies=FRAME))
    for cut in range(start, end):
        nl80211.heard(Link((data[:cut], start, cut)), 3, 0.0, now=101.0)


def test_channels_of_each_radio():
    link = Link(dumped(wiphy(0, {2412: (), 2467: (3,)})), dumped(wiphy(0, {5260: (3, 5), 5955: (2,)})), dumped(wiphy(1, {2437: ()})))
    found = nl80211.channels(link)
    assert set(found) == {0, 1} and set(found[0]) == {2412, 2467, 5260, 5955}
    assert found[0][2412] == {"passive": False, "radar": False, "off": False}
    assert found[0][2467] == {"passive": True, "radar": False, "off": False}
    assert found[0][5260] == {"passive": True, "radar": True, "off": False}
    assert found[0][5955]["off"]
    assert set(nl80211.channels(link, 1)) == {1}


def test_channels_cut_short_do_not_raise():
    data, start, end = dumped(wiphy(0, {2412: (), 5260: (3, 5)}))
    for cut in range(start, end):
        nl80211.channels(Link((data[:cut], start, cut)))


def test_country_of_linux_and_of_one_radio():
    link = Link(dumped(attr(nl80211.A_ALPHA2, b"US\0"), attr(nl80211.A_WIPHY, u32(1))), dumped(attr(nl80211.A_ALPHA2, b"00\0")))
    assert nl80211.country(link) == "00"
    assert nl80211.country(link, 1) == "US"
    assert nl80211.country(Link()) == ""
    assert nl80211.country(netlink(answer(errno.EPERM))) == ""
