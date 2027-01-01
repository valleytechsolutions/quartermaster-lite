"""What the app says when the scan service is not there, and which answer belongs to which question."""

import errno
import json
import socket
import threading

import pytest

from qmradio import nl80211
from qmradio.client import Client, Unavailable


def service(answer):
    """A connect() whose other end sends the replies of answer(message)."""
    near, far = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)

    def run():
        with far:
            while raw := far.recv(9000):
                replies = answer(json.loads(raw))
                if replies is None:
                    return
                for reply in replies:
                    far.send(json.dumps(reply).encode())
    threading.Thread(target=run, daemon=True).start()
    return lambda: near


def polite(message):
    return [{"id": message["id"], "ok": True, "version": 1, "cmd": message["cmd"]}]


def after_hello(answer):
    return service(lambda m: polite(m) if m["cmd"] == "hello" else answer(m))


def refused(connect=None, where=None):
    with pytest.raises(Unavailable) as caught:
        Client(where, connect)
    return caught.value


def test_a_missing_service_is_not_installed(tmp_path, monkeypatch):
    found = refused(where=str(tmp_path / "scan.sock"))
    assert found.errno == errno.ENOENT and found.strerror == "The scan service is not installed."
    monkeypatch.setenv("QM_SCAN_SOCKET", str(tmp_path / "other.sock"))
    assert refused().errno == errno.ENOENT


def test_a_denied_service_says_to_log_in_again():
    def connect():
        raise PermissionError(errno.EACCES, "Permission denied")
    found = refused(connect)
    assert found.errno == errno.EACCES and found.strerror == "Log out and back in once so that this user may scan."
    found = refused(service(lambda m: [{"id": None, "ok": False, "error": "not in the quartermaster-radio group"}]))
    assert found.strerror == "Log out and back in once so that this user may scan."


def test_a_busy_service_does_not_say_to_log_in_again():
    assert "Log out" not in refused(service(lambda m: [{"id": None, "ok": False, "error": "busy"}])).strerror


def test_requests_are_numbered_and_an_older_answer_is_passed_over():
    asked = []

    def answer(message):
        asked.append(message)
        return [{"id": message["id"] - 1, "ok": False, "error": "older"}, *polite(message)]
    client = Client(connect=service(answer))
    assert client.version == 1 and client.alive
    assert client.request("quiet", hci=2)["id"] == 2
    client.scan("wlan0", (2412, 2437), True, False)
    assert [m["id"] for m in asked] == [1, 2, 3]
    assert asked[1] == {"id": 2, "cmd": "quiet", "hci": 2}
    assert asked[2] == {"id": 3, "cmd": "scan", "iface": "wlan0", "freqs": [2412, 2437], "passive": True, "flush": False}
    client.close()
    assert not client.alive


def test_refusals_keep_their_kind():
    codes = {"scan": errno.EBUSY, "up": errno.ENODEV, "country": None}
    client = Client(connect=after_hello(lambda m: [{"id": m["id"], "ok": False, "errno": codes[m["cmd"]], "error": "no"}]))
    with pytest.raises(nl80211.Busy):
        client.scan("wlan0", [2412], False, False)
    for command, code in (("up", errno.ENODEV), ("country", errno.EINVAL)):
        with pytest.raises(OSError) as caught:
            client.request(command)
        assert caught.value.errno == code and not isinstance(caught.value, (nl80211.Busy, Unavailable))
    assert client.alive, "a refusal is an answer: the connection stays"
    client.close()


def test_a_service_that_leaves_is_noticed():
    client = Client(connect=after_hello(lambda m: None))
    for _ in range(2):
        with pytest.raises(Unavailable, match="stopped"):
            client.request("again", hci=0)
        assert not client.alive


def test_an_answer_that_is_no_json_ends_the_connection():
    near, far = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    with far:
        far.send(b"{")
        assert refused(lambda: near).strerror.endswith("The scan service stopped.")
