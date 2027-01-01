"""Quartermaster scan service: the few steps of a scan that Linux reserves for an administrator.

systemd starts it for members of the quartermaster-radio group, holding only CAP_NET_ADMIN and CAP_NET_RAW. It can ask
a Wi-Fi radio to scan channels Linux allows, switch a Wi-Fi interface on, tell Linux the user's country, and turn on
Bluetooth listening. It reads no results: the app reads those itself, without privileges. It cannot connect to,
join, pair with or send data to anything, and it runs no other program.
"""

import array
import errno
import fcntl
import grp
import json
import os
import pwd
import re
import secrets
import select
import signal
import socket
import struct
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from qmradio import nl80211  # noqa: E402

VERSION = 1
GROUP = "quartermaster-radio"
MAX_MESSAGE, MAX_CLIENTS, MAX_FREQS = 4096, 4, 64
IDLE_EXIT = 60.0
SYS_NET = "/sys/class/net"
_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,14}")
_COUNTRY = re.compile(r"[A-Z]{2}")
SIOCGIFFLAGS, SIOCSIFFLAGS, IFF_UP = 0x8913, 0x8914, 1
HCIDEVUP = 0x400448C9
COMMAND_PACKET, EVENT_PACKET = 1, 4
COMMAND_COMPLETE, COMMAND_STATUS, INQUIRY_COMPLETE, LE_META = 0x0E, 0x0F, 0x01, 0x3E
INQUIRY_RESULTS = (0x02, 0x22, 0x2F)
INQUIRY, INQUIRY_CANCEL, READ_COMMANDS = 0x0401, 0x0402, 0x1002
LE_RANDOM, LE_PARAMS, LE_ENABLE, LE_EXT_PARAMS, LE_EXT_ENABLE = 0x2005, 0x200B, 0x200C, 0x2041, 0x2042
LISTEN = 0x60                       # 60 ms windows, back to back: the receiver is never off.


class Refused(Exception):
    pass


def event_filter(*events):
    mask = [0, 0]
    for event in events:
        mask[event >> 5] |= 1 << (event & 31)
    return struct.pack("<IIIHxx", 1 << EVENT_PACKET, mask[0], mask[1], 0)


class Listening:
    """One Bluetooth controller kept listening. The app receives a socket it can only read advertisements from."""

    def __init__(self, number, classic=False, long_range=False):
        self.number, self.classic, self.long_range = number, classic, long_range
        self.lock = threading.Lock()
        self.stopped = False
        self.extended = None
        self.again = 0.0
        self.control = self._socket(event_filter(COMMAND_COMPLETE, COMMAND_STATUS, INQUIRY_COMPLETE))
        self.reports = None
        try:
            try:
                fcntl.ioctl(self.control.fileno(), HCIDEVUP, number)
            except OSError as exc:
                if exc.errno != errno.EALREADY:
                    raise
            self.reports = self._socket(event_filter(LE_META, *INQUIRY_RESULTS))
            self.begin()
        except BaseException:
            self.close()
            raise
        self.thread = threading.Thread(target=self._watch, daemon=True, name="hci%d" % number)
        self.thread.start()

    def _socket(self, wanted):
        sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_RAW | socket.SOCK_CLOEXEC, socket.BTPROTO_HCI)
        try:
            sock.setsockopt(socket.SOL_HCI, socket.HCI_FILTER, wanted)
            sock.bind((self.number,))
            sock.settimeout(1.0)
        except BaseException:
            sock.close()
            raise
        return sock

    def _command(self, opcode, payload=b"", wait=1.5):
        """The status byte and the rest of the answer. None when the controller stays silent."""
        self.control.send(struct.pack("<BHB", COMMAND_PACKET, opcode, len(payload)) + payload)
        until = time.monotonic() + wait
        while time.monotonic() < until:
            try:
                data = self.control.recv(300)
            except TimeoutError:
                return None
            if len(data) >= 7 and data[1] == COMMAND_COMPLETE and struct.unpack_from("<H", data, 4)[0] == opcode:
                return data[6], data[7:]
            if len(data) >= 7 and data[1] == COMMAND_STATUS and struct.unpack_from("<H", data, 5)[0] == opcode:
                return data[3], b""
        return None

    def _ok(self, opcode, payload=b""):
        answer = self._command(opcode, payload)
        if answer is None:
            raise OSError(errno.ETIMEDOUT, "Bluetooth controller does not answer")
        return answer[0] == 0

    def _off(self):
        if self.extended:
            self._command(LE_EXT_ENABLE, b"\0" * 6)
        else:
            self._command(LE_ENABLE, b"\0\0")

    def begin(self):
        """(Re)start listening: off, private random address, back to back windows, on, duplicates kept."""
        with self.lock:
            if self.stopped:
                return
            if self.extended is None:
                answer = self._command(READ_COMMANDS)
                if answer is None:
                    raise OSError(errno.ETIMEDOUT, "Bluetooth controller does not answer")
                known = answer[1]
                self.extended = answer[0] == 0 and len(known) > 37 and known[37] & 0x60 == 0x60
            self._off()
            address = bytearray(secrets.token_bytes(6))
            address[5] &= 0x3F                                  # non-resolvable: it names nobody
            own = 1 if self._ok(LE_RANDOM, bytes(address)) else 0
            if not self._enable(own):
                self.extended = not self.extended
                self._off()
                if not self._enable(own):
                    raise OSError(errno.EIO, "Bluetooth controller refused to listen")
            if self.classic:
                self._command(INQUIRY, b"\x33\x8b\x9e\x08\x00")

    def _enable(self, own):
        if not self.extended:
            return self._ok(LE_PARAMS, struct.pack("<BHHBB", 1, LISTEN, LISTEN, own, 0)) and self._ok(LE_ENABLE, b"\x01\x00")
        one = struct.pack("<BHH", 1, LISTEN, LISTEN)
        both = struct.pack("<BHH", 1, 2 * LISTEN, LISTEN) * 2
        for phys, settings in ((5, both), (1, one)) if self.long_range else ((1, one),):
            if self._ok(LE_EXT_PARAMS, bytes((own, 0, phys)) + settings):
                return self._ok(LE_EXT_ENABLE, b"\x01\x00" + b"\0" * 4)
        return False

    def _watch(self):
        """Ask for the next inquiry when one ends, and listen again when another program turned listening off."""
        while not self.stopped:
            ready, _, _ = select.select([self.control], [], [], 1.0)
            if not ready or self.stopped:
                continue
            with self.lock:
                try:
                    self.control.setblocking(False)
                    data = self.control.recv(300)
                except (BlockingIOError, TimeoutError):
                    continue
                except OSError:
                    return
                finally:
                    try:
                        self.control.settimeout(1.0)
                    except OSError:
                        return
                if self.classic and data[1:2] == bytes((INQUIRY_COMPLETE,)):
                    self._command(INQUIRY, b"\x33\x8b\x9e\x08\x00")
                    continue
            # begin() reads its own answers, so an enable or disable seen here came from somebody else.
            if len(data) >= 6 and data[1] == COMMAND_COMPLETE and \
                    struct.unpack_from("<H", data, 4)[0] in (LE_ENABLE, LE_EXT_ENABLE):
                now = time.monotonic()
                if now >= self.again:
                    self.again = now + 1.0
                    try:
                        self.begin()
                    except OSError:
                        pass

    def close(self):
        with self.lock:
            if self.stopped:
                return
            self.stopped = True
            try:
                if self.classic:
                    self._command(INQUIRY_CANCEL, wait=0.5)
                if self.extended is not None:
                    self._off()
            except OSError:
                pass
            for sock in (self.control, self.reports):
                if sock is not None:
                    sock.close()


class Session:
    """What one connection asked for. Everything it switched on goes off when it closes."""

    def __init__(self, sys_net=SYS_NET, link=None, listening=Listening):
        self.sys_net = sys_net
        self.link = link or nl80211.Netlink()
        self.listening_class = listening
        self.listening, self.raised = {}, set()

    def _wifi(self, name):
        if not isinstance(name, str) or not _NAME.fullmatch(name) or name in (".", "..") or \
                not os.path.isdir(os.path.join(self.sys_net, name, "phy80211")):
            raise Refused("not a Wi-Fi interface")
        return name

    def _flags(self, name, change=None):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            request = struct.pack("16sH14x", name.encode(), 0)
            flags = struct.unpack_from("H", fcntl.ioctl(sock, SIOCGIFFLAGS, request), 16)[0]
            if change is None:
                return flags
            fcntl.ioctl(sock, SIOCSIFFLAGS, struct.pack("16sH14x", name.encode(), change(flags)))

    def do_hello(self):
        return {"version": VERSION}

    def do_up(self, iface):
        name = self._wifi(iface)
        if not self._flags(name) & IFF_UP:
            self._flags(name, lambda flags: flags | IFF_UP)
            self.raised.add(name)
        return {}

    def do_scan(self, iface, freqs, passive=False, flush=False):
        name = self._wifi(iface)
        if not isinstance(freqs, list) or not 0 < len(freqs) <= MAX_FREQS or len(set(map(str, freqs))) != len(freqs) or \
                any(type(f) is not int or not 2400 <= f <= 7125 for f in freqs):
            raise Refused("invalid channels")
        if type(passive) is not bool or type(flush) is not bool:
            raise Refused("invalid scan")
        nl80211.trigger(self.link, socket.if_nametoindex(name), freqs, passive, flush)
        return {}

    def do_country(self, code):
        if not isinstance(code, str) or not _COUNTRY.fullmatch(code):
            raise Refused("invalid country")
        nl80211.set_country(self.link, code)
        return {}

    def do_listen(self, hci, classic=False, long_range=False):
        if type(hci) is not int or not 0 <= hci < 16 or type(classic) is not bool or type(long_range) is not bool:
            raise Refused("invalid Bluetooth controller")
        old = self.listening.pop(hci, None)
        if old is not None:
            old.close()
        found = self.listening[hci] = self.listening_class(hci, classic, long_range)
        return {"extended": bool(found.extended), "fd": found.reports}

    def do_again(self, hci):
        found = self.listening.get(hci) if type(hci) is int else None
        if found is None:
            raise Refused("not listening")
        found.begin()
        return {}

    def do_quiet(self, hci):
        found = self.listening.pop(hci, None) if type(hci) is int else None
        if found is not None:
            found.close()
        return {}

    COMMANDS = {"hello": do_hello, "up": do_up, "scan": do_scan, "country": do_country, "listen": do_listen,
                "again": do_again, "quiet": do_quiet}

    def handle(self, raw):
        """(reply, socket to pass or None)."""
        number = None
        try:
            message = json.loads(raw)
            if not isinstance(message, dict):
                raise Refused("invalid request")
            number = message.pop("id", None)
            if type(number) is not int or not 0 <= number < 2 ** 31:
                number = None
                raise Refused("invalid request")
            action = self.COMMANDS.get(message.pop("cmd", None)) if all(isinstance(k, str) for k in message) else None
            if action is None:
                raise Refused("unknown command")
            result = action(self, **message)
            sock = result.pop("fd", None)
            return dict(result, id=number, ok=True), sock
        except Refused as exc:
            return {"id": number, "ok": False, "error": str(exc)}, None
        except OSError as exc:
            return {"id": number, "ok": False, "errno": exc.errno or 0, "error": (exc.strerror or str(exc))[:120]}, None
        except (ValueError, TypeError, RecursionError):
            return {"id": number, "ok": False, "error": "invalid request"}, None

    def close(self):
        for found in self.listening.values():
            found.close()
        self.listening.clear()
        for name in self.raised:
            try:
                self._flags(name, lambda flags: flags & ~IFF_UP)
            except OSError:
                pass
        self.raised.clear()
        self.link.close()


def allowed(uid, gid, group=GROUP):
    if uid == 0:
        return True
    try:
        target = grp.getgrnam(group).gr_gid
        return target in os.getgrouplist(pwd.getpwuid(uid).pw_name, gid)
    except (KeyError, OSError):
        return False


class Server:
    def __init__(self, listener, session=Session, check=allowed, idle=IDLE_EXIT):
        self.listener, self.session, self.check, self.idle = listener, session, check, idle
        self.lock, self.active, self.last = threading.Lock(), {}, time.monotonic()
        self.stopped = False

    def serve(self):
        """Until nobody has been connected for a minute. systemd starts it again for the next connection."""
        self.listener.settimeout(2.0)
        while not self.stopped:
            try:
                conn, _ = self.listener.accept()
            except TimeoutError:
                with self.lock:
                    if not self.active and time.monotonic() - self.last > self.idle:
                        return
                continue
            threading.Thread(target=self._client, args=(conn,), daemon=True).start()

    def _client(self, conn):
        session = None
        with conn:
            try:
                _, uid, gid = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                with self.lock:
                    full = len(self.active) >= MAX_CLIENTS
                    if not full:
                        self.active[conn] = None
                if full or not self.check(uid, gid):
                    conn.settimeout(2.0)
                    conn.recv(MAX_MESSAGE)         # Closing with a request unread would lose the reason.
                    conn.send(json.dumps({"id": None, "ok": False, "error": "busy" if full else "not in the %s group" % GROUP}).encode())
                    return
                session = self.session()
                while not self.stopped:
                    raw = conn.recv(MAX_MESSAGE + 1)
                    if not raw:
                        return
                    reply, sock = session.handle(raw) if len(raw) <= MAX_MESSAGE else (
                        {"id": None, "ok": False, "error": "invalid request"}, None)
                    extra = [] if sock is None else [
                        (socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", [sock.fileno()]).tobytes())]
                    conn.sendmsg([json.dumps(reply).encode()], extra)
            except OSError:
                pass
            finally:
                if session is not None:
                    session.close()
                with self.lock:
                    self.active.pop(conn, None)
                    self.last = time.monotonic()

    def stop(self):
        self.stopped = True
        with self.lock:
            clients = list(self.active)
        for conn in clients:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        until = time.monotonic() + 5
        while time.monotonic() < until:
            with self.lock:
                if not self.active:
                    return
            time.sleep(0.05)


def main():
    if os.environ.get("LISTEN_FDS") == "1" and os.environ.get("LISTEN_PID") == str(os.getpid()):
        listener = socket.socket(fileno=3)
    else:
        print("This service is started by systemd.", file=sys.stderr)
        return 2
    server = Server(listener)

    def finish(*_):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, finish)
    signal.signal(signal.SIGINT, finish)
    try:
        server.serve()
    finally:
        server.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
