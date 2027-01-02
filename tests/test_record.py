"""Aircraft and LoRa saved outside a wardrive, the wider channel list, the raw capture, and LoRaPipe radios."""

import gzip
import json
from pathlib import Path
import struct
import sys
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vendor/Quartermaster"))
from tests import fakes  # noqa: E402
from quartermaster.lora import mesh, sx1262  # noqa: E402
from quartermaster.modes import engine  # noqa: E402
from quartermaster.system import config, hardware  # noqa: E402
from qmrecord import airlog, capture, channels, loralog, options, pipe  # noqa: E402

pytest.importorskip("cryptography")
NOW = 1_800_000_000.0
NODE, OTHER = 0xA1B2C3D4, 0xA1B2C3D5
FIX = {"valid": True, "latitude": 40.0, "longitude": -75.0, "hdop": 1.0, "age_seconds": 0, "satellites": 9}


class Gps:
    def __init__(self, **fix):
        self.fix = dict(FIX, **fix)

    def snapshot(self):
        return dict(self.fix)


def until(check, seconds=5):
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline, "nothing happened"
        time.sleep(0.005)


def placed(node=NODE):
    return fakes.meshtastic_packet(node, 3, fakes.position(40.1, -75.1))


def listen(tmp_path, radio, gps=None, **options):
    options.setdefault("clock", lambda: NOW)
    saved = []
    live = loralog.RecordingSession(gps or Gps(), lambda: radio, sx1262.plan("US"), tmp_path / "logs",
                                    lambda path, count: saved.append((path, count)), **options)
    return live, saved


def nodes(path):
    return {node["node_id"]: node for node in mesh.load(path)["nodes"]}


# The LoRa screen
def test_what_the_lora_screen_hears_is_saved_for_both_sites(tmp_path):
    radio = fakes.FakeRadio()
    live, saved = listen(tmp_path, radio)
    radio.hear(fakes.meshtastic_packet(NODE, 4, fakes.nodeinfo(NODE, "Ridge", "RDG")))
    radio.hear(placed())
    radio.hear(fakes.meshtastic_packet(OTHER, 4, fakes.nodeinfo(OTHER, "Valley", "VAL")))
    live.begin()
    until(lambda: live.packets == 3)
    live.stop()
    path = live.finish()
    assert saved == [(path, 2)] and path.parent == tmp_path / "logs" and mesh.is_mesh(path)
    data = mesh.load(path)
    assert [r["name"] for r in mesh.wdgwars_records(data)] == ["Ridge"]         # only one says where it is
    assert sorted(n["name"] for n in mesh.wardrift_nodes(data, NOW)) == ["Ridge", "Valley"]
    assert not list(path.parent.glob(".*"))


def test_nothing_heard_writes_nothing(tmp_path):
    live, saved = listen(tmp_path, fakes.FakeRadio())
    live.begin()
    until(lambda: live.state == mesh.LISTENING)
    live.stop()
    assert live.finish() is None and not saved and not (tmp_path / "logs").exists()


def test_a_long_listen_is_saved_each_hour_and_stays_on_the_screen(tmp_path):
    radio = fakes.FakeRadio()
    live, saved = listen(tmp_path, radio, roll=0.2)
    radio.hear(placed())
    live.begin()
    until(lambda: len(saved) == 1)
    assert len(live.mesh) == 1
    radio.hear(placed(OTHER))
    until(lambda: len(saved) == 2)
    live.stop()
    assert live.finish() is None
    assert [set(nodes(path)) for path, _ in saved] == [{"a1b2c3d4"}, {"a1b2c3d5"}]
    assert saved[0][0] != saved[1][0] and len(live.mesh) == 2


def test_a_crash_while_listening_loses_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(loralog, "JOURNAL_SECONDS", 0)
    radio = fakes.FakeRadio()
    live, _ = listen(tmp_path, radio)
    radio.hear(placed())
    live.begin()
    logs = tmp_path / "logs"
    until(lambda: logs.exists() and list(logs.glob(".*.part")))
    live.stop()                                 # and never finished
    engine.recover(logs, ())
    found = list(logs.glob("*.mesh.json.gz"))
    assert len(found) == 1 and set(nodes(found[0])) == {"a1b2c3d4"}


def test_no_journal_while_older_ones_are_being_finished(tmp_path, monkeypatch):
    monkeypatch.setattr(loralog, "JOURNAL_SECONDS", 0)
    held = [True]
    radio = fakes.FakeRadio()
    live, _ = listen(tmp_path, radio, hold=lambda: held[0])
    radio.hear(placed())
    live.begin()
    until(lambda: live.packets == 1)
    time.sleep(0.05)
    logs = tmp_path / "logs"
    assert not logs.exists()
    held[0] = False
    until(lambda: logs.exists() and list(logs.glob(".*.part")))
    live.stop()


def test_times_heard_before_the_gps_told_the_time_are_put_right(tmp_path):
    gps, radio = Gps(valid=False), fakes.FakeRadio()
    live, _ = listen(tmp_path, radio, gps, clock=lambda: 1000.0)
    radio.hear(placed())
    live.begin()
    until(lambda: live.packets == 1)
    gps.fix.update(valid=True, utc="2027-01-15T08:00:00Z", date="2027-01-15")
    live.epoch = live.book.epoch = lambda fix: NOW if fix.get("utc") else 1000.0
    radio.hear(placed(OTHER))
    until(lambda: live.packets == 2)
    live.stop()
    found = nodes(live.finish())
    assert all(node["first_seen"] >= NOW - 1 for node in found.values()) and len(found) == 2


def test_without_the_time_nothing_is_written(tmp_path):
    radio = fakes.FakeRadio()
    live, saved = listen(tmp_path, radio, clock=lambda: 1000.0)
    radio.hear(placed())
    live.begin()
    until(lambda: live.packets == 1)
    live.stop()
    assert live.finish() is None and not saved


# Channels
@pytest.mark.parametrize("country", ["US", "DE", "AU", "NZ", "JP", "IN", "BR", "TW"])
def test_every_preset_gets_a_turn_and_the_common_ones_most(country):
    base = sx1262.plan(country)
    wide = channels.widen(base, country)
    low, high = sx1262.REGIONS[sx1262.COUNTRY_REGION[country]]
    assert wide[:len(base)] == base
    for profile in base:
        assert wide.count(profile) == len(channels.others(country)) or not channels.others(country)
    assert len({channels.air(p) for p in wide}) == len(set(wide))
    for profile in channels.others(country):
        if profile.protocol == "meshtastic":
            half = profile.bandwidth_hz / 2e6
            assert low - 1e-6 <= profile.frequency_hz / 1e6 - half and profile.frequency_hz / 1e6 + half <= high + 1e-6


def test_preset_slots_are_those_of_the_meshtastic_firmware():
    found = {p.label: p.frequency_hz for p in channels.others("US") if p.protocol == "meshtastic"}
    assert found["MediumFast"] == 913_125_000 and found["ShortFast"] == 918_875_000
    assert found["LongTurbo"] and not any("Turbo" in p.label for p in channels.others("DE"))


def test_an_unknown_country_has_no_plan():
    assert channels.widen(sx1262.plan("01"), "01") == []


# A wardrive's listener
def test_a_wardrive_hears_more_presets_and_its_file_names_each_once(tmp_path):
    radio = fakes.FakeRadio()
    live = loralog.RecordingListener(tmp_path, Gps(), lambda: radio, sx1262.plan("US"), clock=lambda: NOW, dwell=0.01)
    live.record("US")
    assert len(live.plan) > len(sx1262.plan("US"))
    radio.hear(placed())
    live.start(NOW)
    until(lambda: len(radio.tuned) > 5)
    live.stop()
    listened = mesh.load(live.finish())["listened"]
    assert len(listened) == len(set(listened)) == 2 + len(channels.others("US"))


# Raw packets
def test_raw_packets_are_kept_as_loratap_without_message_text(tmp_path):
    radio, raw = fakes.FakeRadio(), placed()
    text = fakes.meshtastic_packet(OTHER, 1, b"secret words")
    live, _ = listen(tmp_path, radio)
    live.record(capture=capture.Capture(tmp_path / "lora", "test"))
    radio.hear(raw, -97, 6.25)
    radio.hear(b"\x01\x02broken", crc=False)
    radio.hear(text)
    live.begin()
    until(lambda: live.packets == 2)
    live.stop()
    live.finish()
    pcap, = (tmp_path / "lora").glob("*.lora.pcap")
    log, = (tmp_path / "lora").glob("*.lora.jsonl")
    data = pcap.read_bytes()
    assert struct.unpack("<I", data[20:24])[0] == 270 and raw in data and b"broken" not in data
    lines = [json.loads(line) for line in log.read_text().splitlines()]
    assert lines[0]["format"] == "quartermaster-lora-1" and len(lines) == 3
    assert lines[1]["node"] == "a1b2c3d4" and lines[1]["kind"] == "position" and lines[1]["lat"] == 40.0
    assert lines[2]["kind"] == "text" and "secret" not in log.read_text()
    assert not list((tmp_path / "lora").glob(".*"))


def packet(keep, when=NOW):
    keep.take(sx1262.plan("US")[0], b"\x01" * 40, -90, 5.0, None, when, None, "Packet", "sx1262")


def test_a_capture_is_finished_after_a_crash_and_thrown_away_on_request(tmp_path):
    keep = capture.Capture(tmp_path, "test")
    packet(keep)
    keep.sync(force=True)
    assert not list(tmp_path.glob("quartermaster*"))
    assert len(capture.recover(tmp_path)) == 2
    other = capture.Capture(tmp_path, "test")
    packet(other)
    other.discard()
    assert len(list(tmp_path.iterdir())) == 2


def test_a_capture_starts_a_new_file_when_large_and_ends_when_the_card_is_full(tmp_path, monkeypatch):
    monkeypatch.setattr(capture, "MAX_BYTES", 600)
    keep = capture.Capture(tmp_path, "test")
    for _ in range(12):
        packet(keep)
    keep.finish()
    assert len(list(tmp_path.glob("*.lora.pcap"))) > 1
    full = capture.Capture(tmp_path / "full", "test", free=lambda path: 0)
    packet(full)
    full.sync(force=True)
    assert full.full
    packet(full)
    assert len(list((tmp_path / "full").glob("*.lora.pcap"))) == 1
    early = capture.Capture(tmp_path / "early", "test")
    packet(early, 1000.0)
    assert not (tmp_path / "early").exists()


def test_no_packet_is_lost_between_two_files_and_a_strange_one_is_only_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(capture, "MAX_BYTES", 600)
    keep = capture.Capture(tmp_path, "test")
    for number in range(12):
        packet(keep)
        if number == 4:
            keep.take(sx1262.plan("US")[0], b"", -90, 5.0, None, NOW, None, "Packet", "sx1262")
    keep.finish()
    lines = [json.loads(line) for path in tmp_path.glob("*.lora.jsonl") for line in path.read_text().splitlines()]
    assert sum(line["rec"] == "packet" for line in lines) == 12 and not keep.full


# LoRaPipe
class Board:
    """A serial port with a LoRaPipe board, or with MeshCore's plain command line."""

    def __init__(self, pipe_firmware=True):
        self.out, self.commands, self.closed, self.gone = bytearray(), [], 0, False
        self.pipe = pipe_firmware

    @property
    def in_waiting(self):
        return len(self.out)

    def read(self, size=1):
        if self.gone:
            raise OSError(5, "gone")
        if not self.out:
            time.sleep(0.002)
        data = bytes(self.out[:size])
        del self.out[:size]
        return data

    def write(self, data):
        command = data.decode().strip()
        if not command:
            return
        self.commands.append(command)
        answer = "1.9 (Build: 1 Jan 2027)" if command == "ver" else \
            "Unknown command" if not self.pipe else command if command.startswith("rxlog") else "OK - temp params"
        self.out += ("%s\r\n  -> %s\r\n" % (command, answer)).encode()

    def hear(self, raw, rssi=-101, snr=-4.5):
        self.out += ("12345,RXLOG,%s,%s,%s\r\n" % (rssi, snr, raw.hex())).encode()

    def flush(self):
        pass

    def reset_input_buffer(self):
        self.out.clear()

    def close(self):
        self.closed += 1


def test_a_lorapipe_board_is_tuned_and_listened_with_and_never_sends():
    board = Board()
    radio = pipe.Radio("/dev/ttyACM7", opener=lambda path, tinyusb: board, sleep=lambda seconds: None)
    longfast, meshcore = sx1262.plan("US")
    radio.open(longfast)
    assert board.commands == ["rxlog off", "rxlog off", "tempradio 906.875000,250,11,5,2b,5", "rxlog on"]
    board.hear(placed())
    assert radio.receive(0.2) == (placed(), -101, -4.5, True)
    board.out += b"12345,RXLOG,-101,zz\r\nnoise\r\n"
    assert radio.receive(0.01) is None and radio.receive(0.01) is None
    radio.tune(meshcore)
    assert board.commands[-2] == "tempradio 910.525000,62.5,7,5,12,5"
    radio._renew = 0
    radio.receive(0.01)
    assert board.commands[-2].startswith("tempradio 910.525")
    with pytest.raises(sx1262.TxRefused):
        radio.transmit(b"x", meshcore, 10)
    board.gone = True
    with pytest.raises(sx1262.RadioError, match=sx1262.ABSENT):
        radio.receive(0.05)
    radio.close()
    assert board.closed == 1 and {c.split()[0] for c in board.commands} == {"rxlog", "tempradio"}


def plug(root, name, usb_id="303a:1001", address=5):
    folders = fakes.usb_serial(root, {name: (usb_id, None)})
    usb = root / "usb" / name
    (usb / "busnum").write_text("1\n")
    (usb / "devnum").write_text("%d\n" % address)
    return folders[0]


def test_a_board_is_found_only_after_the_gps_and_the_nodes_had_their_look(tmp_path):
    tty, now, boards = plug(tmp_path, "ttyACM7"), [0.0], []

    def opener(path, tinyusb):
        boards.append((path, tinyusb))
        return Board()
    finder = pipe.Finder(opener=opener, sys_tty=tty, clock=lambda: now[0])
    finder.look()
    assert not boards
    now[0] = 30.0
    path = "/dev/ttyACM7"
    hardware.mark_port(path, "gps")
    finder.look()
    hardware.mark_port(path, None)
    assert hardware.hold_port(path, "node")
    finder.look()
    hardware.let_go_port(path, "node")
    assert not boards
    finder.look()
    assert boards == [(path, False)] and [s.kind for s in finder.sticks()] == ["lorapipe"]
    assert hardware.port_holder(path) == "lora"
    (tmp_path / "usb/ttyACM7/devnum").write_text("6\n")
    assert not finder.sticks()                      # another device on the same name
    finder.look()
    assert hardware.port_holder(path) is None
    finder.wanted = lambda: False
    now[0] = 90.0
    finder.look()
    assert len(boards) == 1


def test_a_board_without_lorapipe_is_asked_twice_and_left_alone(tmp_path):
    tty, now, asked = plug(tmp_path, "ttyUSB3", "10c4:ea60"), [0.0], []
    finder = pipe.Finder(opener=lambda *a: asked.append(a) or Board(False), sys_tty=tty, clock=lambda: now[0])
    for now[0] in (0.0, 30.0, 40.0, 50.0):
        finder.look()
    assert len(asked) == 2 and not finder.sticks() and hardware.port_holder("/dev/ttyUSB3") is None


def test_a_lorapipe_board_is_used_where_no_stick_is(tmp_path):
    board = Board()
    radios = pipe.Radios(sx1262.Cap(None, cardputer=False), find=lambda: [], opener=lambda *a: board, usb_supported=True)
    assert not radios.found
    radios.finder = pipe.Finder(sys_tty=plug(tmp_path, "ttyACM7", "239a:8029"))
    radios.finder.found["/dev/ttyACM7"] = pipe.usbstick.Stick("/dev/ttyACM7", 1, 5, "RAK4631", "", "lorapipe")
    radios._scan()
    radios.look_stick(radios.stick)
    assert radios.found and radios.label == "LoRaPipe" and radios.receive_only
    assert isinstance(radios.radio(), pipe.Radio) and radios.radio().tinyusb


# Aircraft
class Viewer:
    def __init__(self):
        from quartermaster.aircraft.skyview import Seen
        self.now, self.shared = 100.0, False
        plane = Seen("a1b2c3", 99.0)
        plane.flight, plane.alt_baro, plane.gs, plane.track = "TEST12 ", 12000, 300, 90
        plane.lat, plane.lon, plane.pos_time = 40.2, -75.2, 99.0
        self.plane = plane

    def mono(self):
        return self.now

    def status(self):
        return {"shared": self.shared}

    def here(self, fix):
        return 40.0, -75.0

    def planes(self, sort):
        return [(self.plane, 20.0, 45.0)]


def aircraft(path):
    return json.loads(gzip.decompress(path.read_bytes()))["aircraft"]


def test_aircraft_heard_without_a_wardrive_are_saved(tmp_path):
    saved = []
    log = airlog.AirLog(tmp_path / "logs", Viewer(), Gps(), lambda path, count: saved.append((path, count)),
                        clock=lambda: NOW)
    log.step()
    path = log.stop()
    assert saved == [(path, 1)] and path.name.endswith(".aircraft.json.gz")
    plane, = aircraft(path)
    assert plane["hex"] == "a1b2c3" and plane["flight"].strip() == "TEST12" and plane["lat"] == 40.2


def test_aircraft_files_roll_and_stop_when_a_wardrive_logs_them(tmp_path):
    saved, viewer = [], Viewer()
    log = airlog.AirLog(tmp_path, viewer, Gps(), lambda path, count: saved.append(path), clock=lambda: NOW, roll=0)
    log.step()
    assert len(saved) == 1
    log.step()                                      # nothing new was heard
    assert log.sky is None
    log.roll = 3600
    viewer.now = viewer.plane.last = 101.0
    log.step()
    viewer.shared = True
    log.step()
    assert len(saved) == 2 and log.sky is None
    viewer.now = viewer.plane.last = 102.0
    log.step()
    assert log.finish() is None


def test_an_aircraft_journal_is_finished_after_a_crash(tmp_path, monkeypatch):
    monkeypatch.setattr(airlog, "JOURNAL_SECONDS", 0)
    log = airlog.AirLog(tmp_path, Viewer(), Gps(), clock=lambda: NOW, hold=lambda: False)
    log.step()
    assert list(tmp_path.glob(".*.part"))
    engine.recover(tmp_path, ())
    assert len(list(tmp_path.glob("*.aircraft.json.gz"))) == 1


# The settings and the app
def test_the_settings_are_kept_and_offered_once(tmp_path):
    options.install()
    options.install()
    for key in (options.KEEP, options.PRESETS, options.RAW):
        assert sum(item[0] == key for item in config.SETTINGS) == 1
        assert sum(item[0] == key for _, items in config.SECTIONS for item in items) == 1
    path = tmp_path / "config.json"
    cfg = config.load(path)
    assert cfg[options.KEEP] is True and cfg[options.PRESETS] == "all"
    cfg[options.PRESETS], cfg[options.RAW] = "common", False
    config.save(cfg, path)
    again = config.load(path)
    assert again[options.PRESETS] == "common" and again[options.RAW] is False


@pytest.fixture
def app(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "vendor/Quartermaster/tools"))
    import render_screens as samples
    from qmlite.app import LiteApp
    from quartermaster.alerts import tones
    monkeypatch.setattr(tones, "find_player", lambda: None)
    monkeypatch.setattr(samples, "App", LiteApp)
    made = samples.build(tmp_path)
    made.cfg.update(country="US", country_set=True, lora="auto", lora_tx=False)
    made.cap = fakes.FakeCap()
    kicks = made.kicks = []
    monkeypatch.setattr(made.uploader, "kick", lambda: kicks.append(1))
    yield made
    made._lora_stop()


def calls(app):
    while app._calls:
        app._calls.popleft() () if hasattr(app._calls, "popleft") else app._calls.pop(0)()


def test_closing_the_lora_screen_saves_and_uploads(app):
    before = set(app.logs_dir.glob("*.mesh.json.gz")) if app.logs_dir.exists() else set()
    app.cap.the_radio.hear(placed())
    live = app.lora_open()
    assert isinstance(live, loralog.RecordingSession) and app.lora_feed in live.taps
    assert len(live.plan) > 2
    until(lambda: live.packets == 1)
    app.lora_close()
    assert app.lora is None
    new = set(app.logs_dir.glob("*.mesh.json.gz")) - before
    assert len(new) == 1 and list((app.root / "lora").glob("*.pcap"))
    calls(app)
    assert app.kicks and app.toast_text == "Saved 1 mesh node for WDGWars and Wardrift."


def test_saving_can_be_switched_off(app):
    app.cfg.update({options.KEEP: False, options.PRESETS: "common"})
    before = set(app.logs_dir.glob("*"))
    app.cap.the_radio.hear(placed())
    live = app.lora_open()
    assert not isinstance(live, loralog.RecordingSession) and len(live.plan) == 2
    until(lambda: live.packets == 1)
    app.lora_close()
    assert set(app.logs_dir.glob("*")) == before and not (app.root / "lora").exists()


def test_chatting_stays_on_the_channels_of_the_chat(app):
    live = app.lora_open()
    assert len(live.plan) > 2
    app.change("lora_tx", True)
    until(lambda: len(live.plan) == 2)
    app.change("lora_tx", False)
    until(lambda: len(live.plan) > 2)


def test_closing_the_aircraft_screen_saves(app, monkeypatch):
    viewer = Viewer()
    viewer.start, viewer.stop = lambda: None, lambda: None
    app.viewer_factory = lambda: viewer
    monkeypatch.setattr(type(app), "wardriving", False, raising=False)
    before = set(app.logs_dir.glob("*.aircraft.json.gz"))
    app.gps = Gps()
    app.sky_open()
    app.sky_close()
    assert len(set(app.logs_dir.glob("*.aircraft.json.gz")) - before) == 1 and app.airlog is None
    calls(app)
    assert "1 aircraft" in app.toast_text


# From the radio to both sites
def test_what_was_heard_reaches_both_sites(tmp_path):
    from tests import test_uploads as sites
    from quartermaster.online import uploads
    radio = fakes.FakeRadio()
    live, saved = listen(tmp_path, radio)
    radio.hear(placed())
    live.begin()
    until(lambda: live.packets == 1)
    live.stop()
    nodes_file = live.finish()
    planes = airlog.AirLog(tmp_path / "logs", Viewer(), Gps(), clock=lambda: NOW)
    planes.step()
    planes_file = planes.stop()
    site = sites.Site()
    try:
        site.accept_everything()
        for path in (nodes_file, planes_file):
            for service in ("wdgwars", "wardrift"):
                uploads.upload(service, path, sites.KEYS, site.endpoints)
        sent = [request["body"] for request in site.requests if request["method"] == "POST"]
    finally:
        site.close()
    import base64
    wdgwars = [json.loads(base64.b64decode(json.loads(body)["data"])) for body in sent if b'"sig"' in body]
    assert [len(w["meshcore_nodes"]) for w in wdgwars] == [1, 0] and len(wdgwars[1]["aircraft"]) == 1
    others = [body if body[:2] != b"\x1f\x8b" else gzip.decompress(body) for body in sent if b'"sig"' not in body]
    assert len(others) == 2 and b"a1b2c3d4" in others[0] and b"a1b2c3" in others[1]


def test_a_wardrive_gets_the_recording_listener_and_ends_the_screens_listening(app):
    from quartermaster.modes.engine import Wardrive
    from qmrecord.app import RecordApp
    made = []

    class Shell:
        def __init__(self):
            self.wardrive_factory = lambda cfg, gps, **extra: made.append(extra) or Wardrive(cfg, gps, root=app.root,
                                                                                             **extra)

    class Plain(RecordApp, Shell):
        cfg, root, package, release, airlog = app.cfg, app.root, None, "test", None
        stopped = 0

        def _lora_stop(self):
            self.stopped += 1
    plain = Plain()
    assert plain.cfg[options.PRESETS] == "all"
    drive = plain.wardrive_factory(app.cfg, app.gps, lora_only=True)
    assert plain.stopped == 1 and made[0]["lora_only"]
    live = drive.listener(app.logs_dir, app.gps, None, sx1262.plan("US"))
    assert isinstance(live, loralog.RecordingListener) and live.capture is not None and len(live.plan) > 2
