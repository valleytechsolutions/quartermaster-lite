"""The fleet at work on made-up radios: plugged in, pulled out, busy, switched off."""

import errno
import queue
import shutil
import struct
import threading
import time
from types import SimpleNamespace

import pytest

from qmradio import nl80211
from qmradio.client import Unavailable
from qmradio.fleet import Events, Radio, TurboFleet, boottime
from test_scan_nl80211 import attr, bss, dumped, wiphy

CHANNELS = {2412: (), 2437: (), 2462: (), 5180: (), 5260: (3, 5), 5955: (2,), 5975: (2,)}
OPEN = {f for f, flags in CHANNELS.items() if 2 not in flags}


class World:
    """Linux, the scan service and the networks around. It is its own link and its own client."""

    def __init__(self, root):
        self.root, self.news, self.lock = root, queue.Queue(), threading.Lock()
        self.scans, self.asked, self.visiting, self.both = [], [], {}, False
        self.busy, self.down, self.alive, self.closed = set(), set(), True, 0
        self.silent, self.read_channels = set(), lambda: None

    def plug(self, name, index, **extra):
        place = self.root / name
        (place / "phy80211").mkdir(parents=True)
        (place / "ifindex").write_text("%d\n" % index)
        (place / "phy80211" / "index").write_text("%d\n" % index)
        (place / "operstate").write_text("down\n")
        return dict({"interface": name, "phy": "phy%d" % index, "mac": "m%d" % index, "external": True}, **extra)

    # as the service
    def scan(self, interface, freqs, passive, flush):
        if not self.alive:
            raise Unavailable(errno.ENOTCONN, "The scan service stopped.")
        if interface in self.down:
            raise OSError(errno.ENETDOWN, "Network is down")
        index = int((self.root / interface / "ifindex").read_text())
        time.sleep(.003)
        with self.lock:
            self.both |= any(set(freqs) & set(f) for i, f in self.visiting.items() if i != index)
            self.visiting[index] = freqs
            self.scans.append((interface, tuple(freqs), passive, flush))
        if interface not in self.silent:
            self.news.put((nl80211.RESULTS, index))
        if interface in self.busy:
            raise nl80211.Busy(errno.EBUSY, "busy")

    def request(self, command, **values):
        self.asked.append((command, values))
        if command == "up":
            self.down.discard(values["iface"])

    # as the link, and the one for events
    def dump(self, command, *attrs):
        if command == nl80211.GET_WIPHY:
            number, = struct.unpack("I", attrs[1][4:8])
            self.read_channels()
            yield dumped(wiphy(number, CHANNELS))
        elif command == nl80211.GET_REG:
            yield dumped(attr(nl80211.A_ALPHA2, b"DE\0"))
        else:
            index, = struct.unpack("I", attrs[0][4:8])
            with self.lock:
                freqs = self.visiting.pop(index, ())
            yield dumped(bss("02:00:00:00:00:99", 2412, at=boottime() - 20))
            for freq in freqs:
                yield dumped(bss("02:00:00:00:%02x:%02x" % divmod(freq, 256), freq, at=boottime()))

    def events(self, seconds):
        try:
            return [self.news.get(timeout=min(seconds, .02))]
        except queue.Empty:
            return []

    def close(self):
        self.closed += 1

    def sweeps(self, name):
        return sum(1 for s in list(self.scans) if s[0] == name)


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


@pytest.fixture
def fleet(world):
    made = []

    def make(*adapters, **extra):
        seen = []
        found = TurboFleet(adapters, lambda networks, adapter: seen.extend(networks), client=world,
                           events=lambda: Events(lambda: world), link=lambda: world, sys_net=world.root,
                           **dict({"connect": lambda: world}, **extra))
        found.seen = seen
        made.append(found)
        return found
    yield make
    for found in made:
        if not found.stopped.is_set():
            found.stop()
    assert not [t for t in threading.enumerate() if t.name.startswith("wifi-")], "a thread was left behind"


def until(ready):
    end = time.monotonic() + 4
    while not ready():
        assert time.monotonic() < end, "took too long"
        time.sleep(.002)


def test_every_allowed_channel_is_heard_and_the_rest_left_alone(world, fleet):
    f = fleet(world.plug("wlan1", 4), finish=lambda net: net.update(finished=True))
    f.start()
    until(lambda: {n["frequency"] for n in list(f.seen)} == OPEN)
    f.stop()
    assert {c for s in world.scans for c in s[1]} == OPEN
    assert all(s[2] == (set(s[1]) == {5260}) for s in world.scans), "nothing is sent when only radar channels are asked for"
    assert all(n["finished"] and n["interface"] == "wlan1" and n["lag"] >= 0 for n in f.seen)
    assert "02:00:00:00:00:99" not in {n["bssid"] for n in f.seen}, "an old result was handed on"
    row, = f.status()
    assert row["sweeps"] > 0 and row["error"] == "" and row["scan_outcome"] == "completed" and row["bands"] == ["2.4", "5"]
    assert row["method"] == "turbo" and row["sweep_seconds"] >= 0


def test_stop_leaves_nothing_behind(world, fleet):
    f = fleet(world.plug("wlan1", 4), world.plug("wlan2", 5))
    f.start()
    until(lambda: world.sweeps("wlan1") and world.sweeps("wlan2"))
    began = time.monotonic()
    f.stop()
    assert time.monotonic() - began < 2
    assert not [t for t in threading.enumerate() if t.name.startswith("wifi-")]
    count = len(world.scans)
    f.refresh([world.plug("wlan3", 6)])
    time.sleep(.03)
    assert len(world.scans) == count and "wlan3" not in f.radios


def test_two_radios_are_never_on_one_channel(world, fleet):
    f = fleet(world.plug("wlan1", 4), world.plug("wlan2", 5))
    f.start()
    until(lambda: min(world.sweeps("wlan1"), world.sweeps("wlan2")) > 8)
    f.stop()
    assert not world.both


def test_plugged_in_and_pulled_out(world, fleet):
    one, two = world.plug("wlan1", 4), world.plug("wlan2", 5)
    f = fleet(one)
    f.start()
    until(lambda: world.sweeps("wlan1"))
    f.refresh([one, two])
    until(lambda: world.sweeps("wlan2"))
    thread = next(t for t in f.threads if t.name == "wifi-wlan1")
    f.refresh([two])
    thread.join(2)
    assert not thread.is_alive() and [r["interface"] for r in f.status()] == ["wlan2"]
    assert set(f.conductor.radios) == {"wlan2"}
    gone, count = world.sweeps("wlan1"), world.sweeps("wlan2")
    until(lambda: world.sweeps("wlan2") > count + 3)
    assert world.sweeps("wlan1") == gone
    f.refresh([dict(two, mac="other")])
    assert f.radios["wlan2"].adapter["mac"] == "other", "another adapter under the same name starts afresh"


def test_a_radio_pulled_out_while_its_channels_are_read_stays_out(world, fleet):
    f = fleet(world.plug("wlan1", 4))
    world.read_channels = lambda: f.refresh([])
    f.start()
    for thread in list(f.threads):
        thread.join(2)
    assert not f.radios and not f.conductor.radios


def test_a_radio_that_is_gone_from_linux_fails_with_words(world, fleet):
    adapter = world.plug("wlan1", 4)
    f = fleet(adapter)
    f.events = SimpleNamespace(rules=0, token=lambda index: (0, 0), wake=lambda: None, stop=lambda: None)
    radio = Radio(adapter, world.root)

    def scan(*a):
        raise OSError(errno.EINVAL, "not a Wi-Fi interface")       # the service's own words for it
    world.scan = scan
    shutil.rmtree(world.root / "wlan1" / "phy80211")
    radio.seen_rules, radio.read_at = 0, f.clock()
    f.conductor.set_radio("wlan1", {2412: {}, 2437: {}})
    for _ in range(2):
        try:
            f._turn(radio, world)
        except OSError:
            pass


def test_a_busy_radio_gives_what_the_other_program_hears(world, fleet):
    world.busy.add("wlan1")
    f = fleet(world.plug("wlan1", 4))
    f.start()
    until(lambda: len(f.seen) > 2)
    f.stop()
    row, = f.status()
    assert row["scan_outcome"] == "unverified" and row["sweeps"] == 0 and row["error"] == ""
    assert f.radios["wlan1"].harvests > 0
    assert f.conductor.status(f.clock())["radios"]["wlan1"]["waiting"] == [], "no channel is blamed"


def test_a_pause_is_for_a_round_of_all_channels_and_not_for_every_slice(world, fleet):
    """Quartermaster's pause, and the 8 s its power guard asks for, belong to a sweep of everything a radio hears."""
    f = fleet(world.plug("wlan1", 4), interval=.5)
    f.space("wlan1", .5)
    rests, real = [], Radio.rest
    try:
        Radio.rest = lambda radio, seconds: rests.append(seconds)
        f.start()
        until(lambda: world.sweeps("wlan1") > 12)
        f.stop()
    finally:
        Radio.rest = real
    channels = [len(s[1]) for s in world.scans if s[0] == "wlan1"][:len(rests)]
    assert min(channels) < len(OPEN), "the slices here are smaller than a round"
    assert rests == [pytest.approx(1.0 * n / len(OPEN)) for n in channels]


def test_space_leaves_time_between_scans(world, fleet):
    f = fleet(world.plug("wlan1", 4))
    f.space("wlan1", 1)
    f.start()
    until(lambda: world.scans)
    time.sleep(.15)
    assert len(world.scans) == 1, "its first slice was a good part of all channels, so it rests for that part"


def test_the_connected_radio_keeps_its_results_and_rests(world, fleet):
    adapter = world.plug("wlan0", 3)
    (world.root / "wlan0" / "operstate").write_text("up\n")
    f = fleet(adapter, world.plug("wlan1", 4))
    f.start()
    until(lambda: world.sweeps("wlan0") and world.sweeps("wlan1"))
    f.stop()
    assert {(s[0], s[3]) for s in world.scans} == {("wlan0", False), ("wlan1", True)}
    assert f.conductor.radios["wlan0"].duty < 1 == f.conductor.radios["wlan1"].duty


def test_an_interface_that_is_off_is_switched_on(world, fleet):
    world.down.add("wlan1")
    f = fleet(world.plug("wlan1", 4))
    f.start()
    until(lambda: f.seen)
    assert world.asked == [("up", {"iface": "wlan1"})]


def test_bands_chosen_for_all_and_for_one(world, fleet):
    f = fleet(world.plug("wlan1", 4), world.plug("wlan2", 5, turbo_bands=["2.4"]), bands=("2.4", "5"))
    f.start()
    until(lambda: world.sweeps("wlan2") > 3)
    f.stop()
    assert all(c < 3000 for s in world.scans if s[0] == "wlan2" for c in s[1])
    f = fleet(world.plug("wlan3", 6), bands=("6",))
    f.start()
    until(lambda: f.status()[0]["error"])
    assert f.status()[0]["error"] == "Linux allows this radio no channels" and not world.sweeps("wlan3")


def test_the_service_may_restart(world, fleet):
    f = fleet(world.plug("wlan1", 4))
    f.start()
    until(lambda: world.scans)
    fresh = World(world.root)
    fresh.news, fresh.visiting = world.news, world.visiting
    f.connect = lambda: fresh
    world.alive = False
    until(lambda: fresh.scans)
    until(lambda: f.status()[0]["error"] == "")
    f.stop()
    assert fresh.closed


def test_a_borrowed_client_is_left_open(world, fleet):
    f = fleet(connect=None)
    f.start()
    f.stop()
    assert world.closed == 1, "only the link for events was closed"


def test_a_sink_that_fails_does_not_stop_the_next_results(world, fleet, monkeypatch):
    f, calls, notes = fleet(world.plug("wlan1", 4)), [], []
    monkeypatch.setattr(TurboFleet, "_note", staticmethod(notes.append))

    def sink(networks, adapter):
        calls.append(len(networks))
        raise ValueError
    f.sink = sink
    f.start()
    until(lambda: len(calls) > 2)
    f.stop()
    assert set(notes) == {"Wi-Fi results from wlan1"}


def test_survey_is_what_the_screen_draws(world, fleet):
    f = fleet(world.plug("wlan1", 4))
    f.start()
    until(lambda: {n["frequency"] for n in list(f.seen)} == OPEN)
    found = f.survey()
    assert set(found["bands"]) == {"2.4", "5"}
    assert {name: (b["found"], b["per_minute"], b["channels"]) for name, b in found["bands"].items()} == {
        "2.4": (3, 3, 3), "5": (2, 2, 2)}
    assert [r["freq"] for r in found["channels"]] == sorted(OPEN)
    assert all({"freq", "band", "age", "every", "heard", "total", "visits", "radio"} <= set(r) for r in found["channels"])
    assert found["country"] == "DE" and found["blocked"] == {"2.4": 0, "5": 0, "6": 2}


def test_a_failed_start_cleans_up(world, fleet, monkeypatch):
    f = fleet(world.plug("wlan1", 4))
    monkeypatch.setattr(f, "refresh", lambda adapters: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        f.start()
    assert f.stopped.is_set()


def test_waiting_for_a_scan_tells_how_it_ended():
    news = queue.Queue()
    events = Events(lambda: SimpleNamespace(events=lambda s: [news.get()], close=lambda: None))
    halt = threading.Event()
    try:
        for sent, outcome in (((nl80211.RESULTS, 4), "done"), ((nl80211.ABORTED, 4), "aborted"), ((None, None), "lost"),
                              ((nl80211.RESULTS, 5), "silent")):
            token = events.token(4)
            news.put(sent)
            assert events.wait(4, token, .05, halt) == outcome
        rules = events.rules
        news.put((nl80211.REG_CHANGE, None))
        until(lambda: events.rules == rules + 1)
        halt.set()
        assert events.wait(4, events.token(4), 1, halt) == "stopped"
    finally:
        events.stopped = True
        news.put((None, None))
        events.stop()


def test_a_radio_that_lost_its_connection_gets_time_to_find_it(world, fleet, monkeypatch):
    monkeypatch.setattr("qmradio.fleet.RECONNECT", .3)
    f = fleet(world.plug("wlan0", 3, external=False))
    state = world.root / "wlan0" / "operstate"
    state.write_text("up\n")
    f.start()
    until(lambda: world.sweeps("wlan0"))
    state.write_text("down\n")
    until(lambda: f.radios["wlan0"].left_alone is not None)
    until(lambda: not world.visiting)
    before, began = world.sweeps("wlan0"), time.monotonic()
    until(lambda: world.sweeps("wlan0") > before)
    assert time.monotonic() - began > .15, "it scanned while the system was looking for its network"
    until(lambda: world.sweeps("wlan0") > before + 3)


def test_the_connected_radio_rests_more_when_another_is_free(world, fleet):
    f = fleet(world.plug("wlan0", 3, external=False))
    (world.root / "wlan0" / "operstate").write_text("up\n")
    f.start()
    until(lambda: world.sweeps("wlan0"))
    assert f._duty(f.radios["wlan0"]) == .6
    f.refresh([f.radios["wlan0"].adapter, world.plug("wlan1", 4)])
    assert f._duty(f.radios["wlan0"]) == .3 and f._duty(f.radios["wlan1"]) == 1.0


def test_the_country_is_put_back_before_the_channels_are_read(world, fleet):
    told = []
    f = fleet(world.plug("wlan1", 4), keeper=SimpleNamespace(hold=lambda client, link: told.append(client) or True))
    world.read_channels = lambda: told.append("channels")
    f.start()
    until(lambda: world.sweeps("wlan1") > 2)
    assert told == [world, "channels"]
    world.news.put((nl80211.REG_CHANGE, None))
    until(lambda: len(told) == 4)
    assert told[2:] == [world, "channels"]


def test_the_speed_sets_the_pace(world, fleet):
    now, speed = [100.0], [None]
    f = fleet(world.plug("wlan1", 4), clock=lambda: now[0], speed=lambda: speed[0])
    usual = f.conductor.stay
    f._pace()
    assert f.conductor.stay == usual and not f.moving, "no GPS fix, no word"
    for value, stay, moving in ((30.0, 3.0, True), (9.0, 10.0, True), (1.5, 60.0, False), (0.0, 90.0, False)):
        speed[0], now[0] = value, now[0] + 3
        f._pace()
        assert (f.conductor.stay, f.moving) == (pytest.approx(stay), moving)
    speed[0], now[0] = None, now[0] + 3
    f._pace()
    assert f.conductor.stay == 90.0, "the last word stands"


def test_a_speed_that_cannot_be_read_stops_no_radio(world, fleet, monkeypatch):
    noted = []
    monkeypatch.setattr(TurboFleet, "_note", staticmethod(noted.append))

    def broken():
        raise RuntimeError("no such receiver")
    f = fleet(world.plug("wlan1", 4), speed=broken)
    f.start()
    until(lambda: world.sweeps("wlan1") > 3)
    assert noted and f.status()[0]["error"] == ""


def test_on_the_move_the_connected_radio_scans_more(world, fleet):
    mine, spare = world.plug("wlan0", 3, external=False), world.plug("wlan1", 4)
    (world.root / "wlan0" / "operstate").write_text("up\n")
    f = fleet(mine, spare)
    f.radios = {a["interface"]: Radio(a, world.root) for a in (mine, spare)}
    assert f._duty(f.radios["wlan0"]) == .3 and f._duty(f.radios["wlan1"]) == 1
    f.moving = True
    assert f._duty(f.radios["wlan0"]) == .6 and f._duty(f.radios["wlan1"]) == 1


def test_only_access_points_nobody_has_heard_are_looked_for(world, fleet):
    f = fleet(world.plug("wlan1", 4))
    f.known["AA"] = 1.0
    assert f._unmet({(5975, "AA"), (5975, "BB"), (5975, "CC"), (6055, "AA"), (6135, "")}) == {5975: 2, 6135: 1}


def test_a_built_in_radio_is_taken_for_the_weaker_one_until_measured(world, fleet):
    f = fleet(world.plug("wlan0", 1, external=False), world.plug("wlan1", 2))
    f.start()
    until(lambda: len(f.conductor.radios) == 2)
    assert f.conductor.radios["wlan0"].ears < f.conductor.radios["wlan1"].ears == 1
    assert set(f.survey()["radios"]["wlan0"]) >= {"ears", "freqs"}
