"""Keys and touch, read together and handed to Quartermaster as the keys the CardputerZero sends.

The HackberryPi's BlackBerry keyboard is an ordinary USB keyboard, so Quartermaster's own evdev reader takes it as it
is: every letter shortcut works as on the Cardputer. Touch never needs logic of its own: a tap on something drawn
as a target is that target's key, a drag up or down is UP or DOWN once for each row it travels, and a swipe to the
right is Esc, back.
"""

import os
from pathlib import Path
import select
import struct
import time

from quartermaster.ui.keys import EvdevInput, Key

TAP_SLOP = 24       # px a finger may wander and still tap
TAP_TIME = 0.6      # s
ROW_STEP = 56       # px of drag for one UP or DOWN
SWIPE_BACK = 200    # px to the right, with little up or down, for Esc
LONG_PRESS = 0.7    # s held still for the screen's long press (its actions, Tab)

EVENT = struct.Struct("llHHi")
EV_KEY, EV_ABS, EV_SYN = 1, 3, 0
BTN_TOUCH = 330
ABS_X, ABS_Y, ABS_MT_X, ABS_MT_Y = 0, 1, 53, 54
EVIOCGABS = 0x80184540  # EVIOCGABS(0): add the axis


def key(name):
    return Key(name, name if len(name) == 1 else (" " if name == "SPACE" else ""))


class Gestures:
    """Turns (kind, x, y, seconds) into keys. `targets` gives [(box, key name)] for what is on screen now."""

    def __init__(self, targets=lambda: ()):
        self.targets = targets
        self.start = None
        self.last = None
        self.moved = 0
        self.long_sent = False

    def hit(self, x, y):
        for (x0, y0, x1, y1), name in reversed(list(self.targets())):
            if x0 <= x <= x1 and y0 <= y <= y1:
                return name
        return None

    def feed(self, kind, x, y, at):
        out = []
        if kind == "down":
            self.start, self.last, self.moved, self.long_sent = (x, y, at), (x, y), 0, False
            return out
        if self.start is None:
            return out
        x0, y0, t0 = self.start
        if kind == "move":
            steps = int((y - y0) / ROW_STEP) - self.moved
            if abs(y - y0) > TAP_SLOP and steps:
                # A finger moving up drags the list up, which shows what is further down.
                out += [key("DOWN" if steps < 0 else "UP")] * abs(steps)
                self.moved += steps
            self.last = (x, y)
            if not self.long_sent and abs(x - x0) < TAP_SLOP and abs(y - y0) < TAP_SLOP and at - t0 >= LONG_PRESS:
                self.long_sent = True
                out.append(key("TAB"))
            return out
        # up
        self.start = None
        if self.long_sent:
            return out
        dx, dy = x - x0, y - y0
        if dx > SWIPE_BACK and abs(dy) < dx / 2:
            return [key("ESC")]
        if abs(dx) < TAP_SLOP and abs(dy) < TAP_SLOP and at - t0 <= TAP_TIME:
            name = self.hit(x, y)
            if name:
                out.append(key(name))
        return out

    def held(self, now):
        """A finger held still long enough is a long press, even before it moves or lifts."""
        if self.start is None or self.long_sent:
            return []
        x0, y0, t0 = self.start
        x, y = self.last
        if abs(x - x0) < TAP_SLOP and abs(y - y0) < TAP_SLOP and now - t0 >= LONG_PRESS:
            self.long_sent = True
            return [key("TAB")]
        return []


def find_touchscreens(proc=Path("/proc/bus/input/devices")):
    """Input devices that report absolute positions and a touch, such as the HackberryPi's FT5x06 panel."""
    paths = []
    try:
        blocks = proc.read_text(errors="replace").split("\n\n")
    except OSError:
        return paths
    for block in blocks:
        lines = block.splitlines()
        handlers = next((line for line in lines if line.startswith("H: Handlers=")), "")
        abs_bits = next((line for line in lines if line.startswith("B: ABS=")), "")
        events = [h for h in handlers.split("=", 1)[-1].split() if h.startswith("event")]
        if not events or not abs_bits:
            continue
        bits = int(abs_bits.split("=", 1)[1].replace(" ", "") or "0", 16)
        if bits & (1 << ABS_MT_X) or (bits & 1 and bits & 2 and "mouse" not in handlers):
            paths.append("/dev/input/" + events[0])
    return paths


class EvdevTouch:
    """Reads a touchscreen straight from evdev, for when the frame goes to /dev/fb0 and SDL is not there."""

    def __init__(self, paths=None, size=720):
        self.size = size
        self.devices = {}
        for path in paths if paths is not None else find_touchscreens():
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                continue
            self.devices[fd] = {"range": (self._range(fd, ABS_MT_X) or self._range(fd, ABS_X),
                                          self._range(fd, ABS_MT_Y) or self._range(fd, ABS_Y)),
                                "x": 0, "y": 0, "down": False, "was": False}

    @staticmethod
    def _range(fd, axis):
        import fcntl
        try:
            data = fcntl.ioctl(fd, EVIOCGABS + axis, bytes(24))
        except OSError:
            return None
        _, low, high, _, _, _ = struct.unpack("6i", data)
        return (low, high) if high > low else None

    def take(self):
        out = []
        if not self.devices:
            return out
        ready, _, _ = select.select(list(self.devices), [], [], 0)
        for fd in ready:
            state = self.devices[fd]
            try:
                data = os.read(fd, EVENT.size * 64)
            except BlockingIOError:
                continue
            except OSError:
                os.close(fd)
                del self.devices[fd]
                continue
            for offset in range(0, len(data) - EVENT.size + 1, EVENT.size):
                _, _, kind, code, value = EVENT.unpack_from(data, offset)
                if kind == EV_ABS and code in (ABS_X, ABS_MT_X):
                    state["x"] = self._scale(value, state["range"][0])
                elif kind == EV_ABS and code in (ABS_Y, ABS_MT_Y):
                    state["y"] = self._scale(value, state["range"][1])
                elif kind == EV_KEY and code == BTN_TOUCH:
                    state["down"] = value != 0
                elif kind == EV_SYN:
                    now = time.monotonic()
                    if state["down"] and not state["was"]:
                        out.append(("down", state["x"], state["y"], now))
                    elif state["down"]:
                        out.append(("move", state["x"], state["y"], now))
                    elif state["was"]:
                        out.append(("up", state["x"], state["y"], now))
                    state["was"] = state["down"]
        return out

    def _scale(self, value, span):
        if not span:
            return value
        low, high = span
        return (value - low) * self.size / (high - low)

    def close(self):
        for fd in list(self.devices):
            os.close(fd)
        self.devices.clear()


class LiteInput:
    """Quartermaster's keyboard reader, with the touches turned into keys added to what it reads."""

    def __init__(self, keyboard, pointer, gestures):
        self.keyboard, self.pointer, self.gestures = keyboard, pointer, gestures

    def poll(self, timeout):
        keys = []
        if self.pointer is not None:
            for event in self.pointer.take():
                keys += self.gestures.feed(*event)
            keys += self.gestures.held(time.monotonic())
        keys += self.keyboard.poll(0 if keys else timeout)
        return keys

    def flush(self):
        getattr(self.keyboard, "flush", lambda: None)()
        if self.pointer is not None:
            self.pointer.take()

    def close(self):
        self.keyboard.close()
        getattr(self.pointer, "close", lambda: None)()


def open_input(display, gestures):
    pointer = display.pointer if display.pointer is not None else EvdevTouch()
    return LiteInput(EvdevInput(), pointer, gestures)
