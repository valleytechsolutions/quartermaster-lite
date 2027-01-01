"""The scan service does what it is for, and nothing for anybody else."""

import errno
import fcntl
import json
import os
import socket
import struct
import threading
from types import SimpleNamespace

import pytest

from qmradio import helper, nl80211
from qmradio.client import Client


class Link:
    def __init__(self):
        self.sent, self.closed = [], False

    def request(self, command, *attrs):
        self.sent.append(command)

    def close(self):
        self.closed = True


class Ear:
    """A Bluetooth controller that only remembers what was asked of it."""
    extended = True

    def __init__(self, number, classic, long_range):
        self.asked, self.closed, self.restarts = (number, classic, long_range), False, 0
        self.reports, self.far = pair()

    def begin(self):
        self.restarts += 1

    def close(self):
        self.closed = True


def pair():
    return socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)


@pytest.fixture
def session(tmp_path, monkeypatch):
    (tmp_path / "wlan0" / "phy80211").mkdir(parents=True)
    (tmp_path / "eth0").mkdir()
    monkeypatch.setattr(socket, "if_nametoindex", lambda name: 3)
    return helper.Session(str(tmp_path), Link(), Ear)


def ask(session, **message):
    return session.handle(json.dumps(dict({"id": 1}, **message)).encode())[0]


def test_hello_and_scan(session):
    assert ask(session, cmd="hello") == {"id": 1, "ok": True, "version": helper.VERSION}
    assert ask(session, cmd="scan", iface="wlan0", freqs=[2412, 7115], passive=True, flush=False)["ok"]
    assert ask(session, cmd="country", code="DE")["ok"]
    assert session.link.sent == [nl80211.TRIGGER, nl80211.SET_REG]


@pytest.mark.parametrize("name", ["", ".", "..", "eth0", "wlan9", "../wlan0", "wlan0/", "wlan0\n", "a" * 16, "-wlan0", None, 3, ["wlan0"]])
def test_only_a_wifi_interface_is_scanned_or_switched_on(session, name):
    for reply in (ask(session, cmd="scan", iface=name, freqs=[2412]), ask(session, cmd="up", iface=name)):
        assert not reply["ok"] and reply["error"] == "not a Wi-Fi interface"
    assert session.link.sent == []


@pytest.mark.parametrize("freqs", [[], None, "2412", 2412, {"2412": 1}, [2399], [7126], [-1], [2412.0], ["2412"], [True], [None],
                                   [2412, 2412], [10 ** 30], list(range(2400, 2400 + helper.MAX_FREQS + 1))])
def test_bad_channels_are_refused(session, freqs):
    assert ask(session, cmd="scan", iface="wlan0", freqs=freqs)["error"] == "invalid channels"
    assert session.link.sent == []


def test_as_many_channels_as_allowed(session):
    assert ask(session, cmd="scan", iface="wlan0", freqs=list(range(2400, 2400 + helper.MAX_FREQS)))["ok"]


@pytest.mark.parametrize("extra", [{"passive": 1}, {"flush": "yes"}, {"passive": None}])
def test_scan_options_are_yes_or_no(session, extra):
    assert ask(session, cmd="scan", iface="wlan0", freqs=[2412], **extra)["error"] == "invalid scan"


@pytest.mark.parametrize("code", ["", "de", "D", "DEU", "00", "D\n", "ÄÖ", None, 49, ["DE"]])
def test_a_country_is_two_capitals(session, code):
    assert ask(session, cmd="country", code=code)["error"] == "invalid country"
    assert session.link.sent == []


@pytest.mark.parametrize("message", [
    {"cmd": "connect"}, {"cmd": None}, {}, {"cmd": "handle"}, {"cmd": "do_scan"}])
def test_unknown_commands(session, message):
    assert ask(session, **message) == {"id": 1, "ok": False, "error": "unknown command"}


@pytest.mark.parametrize("raw", [b"", b"{", b"\xff\xfe", b"[]", b"3", b"null", b"[" * 4000, b'{"cmd":"hello"}', b'{"cmd":"hello","id":true}',
                                 b'{"cmd":"hello","id":-1}', b'{"cmd":"hello","id":"1"}', b'{"cmd":["hello"],"id":1}',
                                 b'{"cmd":"hello","id":1,"self":2}', b'{"cmd":"scan","id":1}', b'{"cmd":"hello","id":1,"more":2}'])
def test_nonsense_is_answered_not_raised(session, raw):
    reply, passed = session.handle(raw)
    assert not reply["ok"] and reply["error"] == "invalid request" and passed is None


def test_the_kernels_refusal_keeps_its_number(session):
    session.link.request = lambda *a: (_ for _ in ()).throw(nl80211.Busy(errno.EBUSY, "busy"))
    assert ask(session, cmd="scan", iface="wlan0", freqs=[2412])["errno"] == errno.EBUSY


def test_what_was_switched_on_goes_off_with_the_session(session, monkeypatch):
    state = {"wlan0": 0x1002}

    def flags(name, change=None):
        if change:
            state[name] = change(state[name])
        return state[name]
    monkeypatch.setattr(session, "_flags", flags)
    assert ask(session, cmd="up", iface="wlan0")["ok"] and state["wlan0"] == 0x1003
    session.close()
    assert state["wlan0"] == 0x1002 and session.link.closed


def test_an_interface_that_was_on_stays_on(session, monkeypatch):
    changes = []
    monkeypatch.setattr(session, "_flags", lambda name, change=None: changes.append(change) or helper.IFF_UP)
    ask(session, cmd="up", iface="wlan0")
    session.close()
    assert changes == [None]


def test_bluetooth_listens_restarts_and_stops(session):
    reply, passed = session.handle(b'{"id":1,"cmd":"listen","hci":0,"classic":true}')
    ear = session.listening[0]
    assert reply == {"id": 1, "ok": True, "extended": True} and passed is ear.reports and ear.asked == (0, True, False)
    assert ask(session, cmd="again", hci=0)["ok"] and ear.restarts == 1
    session.handle(b'{"id":1,"cmd":"listen","hci":0}')
    assert ear.closed
    ear = session.listening[0]
    assert ask(session, cmd="quiet", hci=0)["ok"] and ear.closed
    assert ask(session, cmd="again", hci=0)["error"] == "not listening"
    for hci in (-1, 16, "0", True, None):
        assert ask(session, cmd="listen", hci=hci)["error"] == "invalid Bluetooth controller"


def serve(server):
    near, far = pair()
    thread = threading.Thread(target=server._client, args=(far,), daemon=True)
    thread.start()
    return near, thread


def test_a_client_talks_to_the_service_and_receives_a_socket(session):
    server = helper.Server(None, session=lambda: session, check=lambda uid, gid: uid == os.getuid())
    near, thread = serve(server)
    client = Client(connect=lambda: near)
    client.scan("wlan0", [2412], False, False)
    with pytest.raises(OSError, match="invalid channels"):
        client.scan("wlan0", [1], False, False)
    extended, sock = client.listen(1)
    ear = session.listening[1]
    ear.far.send(b"heard")
    assert extended and sock.recv(10) == b"heard"
    sock.close()
    client.close()
    thread.join(2)
    assert not thread.is_alive() and ear.closed and session.link.closed and not server.active


def test_a_message_that_is_too_long_is_refused(session):
    near, thread = serve(helper.Server(None, session=lambda: session, check=lambda *a: True))
    with near:
        near.send(b" " * (helper.MAX_MESSAGE + 1))
        assert json.loads(near.recv(999))["error"] == "invalid request"
    thread.join(2)


def turned_away(check, others):
    """What a client reads that said hello and was not let in."""
    server = helper.Server(None, session=lambda: pytest.fail("a session was opened"), check=check)
    server.active = dict.fromkeys(range(others))
    near, far = pair()
    with near:
        near.settimeout(1)
        near.send(b'{"id":1,"cmd":"hello"}')
        server._client(far)
        assert len(server.active) == others
        return json.loads(near.recv(999))["error"]


@pytest.mark.parametrize("check, others", [(lambda *a: False, 0), (lambda *a: True, helper.MAX_CLIENTS)])
def test_a_stranger_and_one_client_too_many_get_no_session(check, others):
    try:
        turned_away(check, others)
    except ConnectionResetError:
        pass


@pytest.mark.parametrize("check, others, words", [
    (lambda *a: False, 0, "not in the quartermaster-radio group"), (lambda *a: True, helper.MAX_CLIENTS, "busy")])
def test_who_is_turned_away_reads_why(check, others, words):
    assert turned_away(check, others) == words


def test_root_and_members_of_the_group_are_allowed(monkeypatch):
    monkeypatch.setattr(helper.grp, "getgrnam", lambda name: SimpleNamespace(gr_gid=77))
    monkeypatch.setattr(helper.pwd, "getpwuid", lambda uid: SimpleNamespace(pw_name="user%d" % uid))
    monkeypatch.setattr(os, "getgrouplist", lambda name, gid: [gid, 77] if name == "user5" else [gid])
    assert helper.allowed(0, 0) and helper.allowed(5, 100) and not helper.allowed(6, 100)
    monkeypatch.setattr(helper.grp, "getgrnam", lambda name: {}[name])
    assert not helper.allowed(5, 100) and helper.allowed(0, 0)


def test_the_service_leaves_when_nobody_came():
    class Listener:
        def settimeout(self, seconds):
            pass

        def accept(self):
            raise TimeoutError
    helper.Server(Listener(), idle=-1).serve()


class Controller:
    """Answers HCI commands. `refuses` names those it does not know."""

    def __init__(self, extended, refuses=()):
        self.near, self.far = pair()
        self.extended, self.refuses, self.sent, self.answers = extended, refuses, [], []

    def fileno(self):
        return self.near.fileno()

    def send(self, data):
        opcode = struct.unpack_from("<H", data, 1)[0]
        self.sent.append((opcode, data[4:]))
        known = bytearray(64)
        known[37] = 0x60 if self.extended else 0
        status = 1 if opcode in self.refuses else 0
        self.answers.append(struct.pack("<BBBBHB", 4, helper.COMMAND_COMPLETE, 4, 1, opcode, status) +
                            (bytes(known) if opcode == helper.READ_COMMANDS else b""))

    def recv(self, size):
        return self.answers.pop(0)

    def settimeout(self, seconds):
        pass

    def setblocking(self, on):
        pass

    def close(self):
        pass


@pytest.mark.parametrize("extended, refuses, uses", [
    (True, (), helper.LE_EXT_ENABLE), (False, (), helper.LE_ENABLE), (True, (helper.LE_EXT_PARAMS,), helper.LE_ENABLE)])
def test_listening_is_passive_private_and_ends_with_off(monkeypatch, extended, refuses, uses):
    controller = Controller(extended, refuses)
    monkeypatch.setattr(helper.Listening, "_socket", lambda self, wanted: controller)
    monkeypatch.setattr(helper.Listening, "_watch", lambda self: None)
    monkeypatch.setattr(fcntl, "ioctl", lambda *a: 0)
    ear = helper.Listening(0)
    sent = dict(controller.sent)
    assert sent[helper.LE_RANDOM][5] & 0xC0 == 0
    assert controller.sent[-1][0] == uses and controller.sent[-1][1][0] == 1
    ear.close()
    assert controller.sent[-1][0] == uses and controller.sent[-1][1][0] == 0


def test_a_controller_that_refuses_everything_is_an_error(monkeypatch):
    controller = Controller(True, (helper.LE_EXT_PARAMS, helper.LE_PARAMS))
    monkeypatch.setattr(helper.Listening, "_socket", lambda self, wanted: controller)
    monkeypatch.setattr(fcntl, "ioctl", lambda *a: 0)
    with pytest.raises(OSError, match="refused to listen"):
        helper.Listening(0)
