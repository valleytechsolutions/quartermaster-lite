"""The app's connection to the scan service."""

import errno
import itertools
import json
import os
import socket
import threading

from qmradio import nl80211

SOCKET = "/run/quartermaster-lite/scan.sock"


def path():
    return os.environ.get("QM_SCAN_SOCKET") or SOCKET


class Unavailable(OSError):
    """The service is not installed, or this user may not use it."""


class Client:
    def __init__(self, where=None, connect=None, timeout=8.0):
        self.lock = threading.Lock()
        self.numbers = itertools.count(1)
        self.sock = None
        try:
            if connect is not None:
                self.sock = connect()
            else:
                self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET | socket.SOCK_CLOEXEC)
                self.sock.connect(where or path())
            self.sock.settimeout(timeout)
            self.version = self.request("hello")["version"]
        except (OSError, KeyError) as exc:
            self.close()
            words = {errno.ENOENT: "The scan service is not installed.",
                     errno.EUSERS: "Other programs are using the scan service.",
                     errno.EACCES: "Log out and back in once so that this user may scan."}
            raise Unavailable(getattr(exc, "errno", 0) or 0, words.get(getattr(exc, "errno", 0), getattr(exc, "strerror", "") or str(exc))) from exc

    def request(self, command, **values):
        reply, fds = self._exchange(command, values)
        for fd in fds:
            os.close(fd)
        return reply

    def _exchange(self, command, values):
        with self.lock:
            if self.sock is None:
                raise Unavailable(errno.ENOTCONN, "The scan service stopped.")
            number = next(self.numbers)
            try:
                self.sock.send(json.dumps(dict(values, cmd=command, id=number)).encode())
                while True:
                    raw, fds, _, _ = socket.recv_fds(self.sock, 8192, 1)
                    if not raw:
                        raise Unavailable(errno.ENOTCONN, "The scan service stopped.")
                    reply = json.loads(raw)
                    if reply.get("id") in (number, None):
                        break
                    for fd in fds:
                        os.close(fd)
            except (OSError, ValueError) as exc:
                self._drop()
                raise Unavailable(getattr(exc, "errno", 0) or errno.EIO, "The scan service stopped.") from exc
        if reply.get("ok"):
            return reply, fds
        code = reply.get("errno") or errno.EINVAL
        if code == errno.EBUSY:
            raise nl80211.Busy(code, reply.get("error"))
        if reply.get("id") is None:
            raise Unavailable(errno.EUSERS if reply.get("error") == "busy" else errno.EACCES, reply.get("error"))
        raise OSError(code, reply.get("error"))

    @property
    def alive(self):
        return self.sock is not None

    def scan(self, interface, freqs, passive, flush):
        self.request("scan", iface=interface, freqs=list(freqs), passive=passive, flush=flush)

    def listen(self, number, classic=False, long_range=False):
        """(extended, socket of raw advertisement events)."""
        reply, fds = self._exchange("listen", {"hci": number, "classic": classic, "long_range": long_range})
        return reply["extended"], socket.socket(fileno=fds[0])

    def _drop(self):
        sock, self.sock = self.sock, None
        if sock is not None:
            sock.close()

    def close(self):
        self._drop()
