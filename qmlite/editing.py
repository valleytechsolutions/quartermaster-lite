"""Focused, single-line editing for Lite; the shared handheld screens stay unchanged."""
import time
from types import MethodType

from quartermaster.ui.screens.dialogs import TextInput


def attach(screen):
    if not isinstance(screen, TextInput) or hasattr(screen, "cursor"):
        return
    screen.cursor = len(screen.value)
    screen.anchor = screen.cursor
    screen.COLUMNS = 12  # Match Lite's touch symbol grid.
    original = screen.handle

    def insert(self, text):
        lo, hi = sorted((self.cursor, self.anchor))
        text = "".join(c for c in text if c.isprintable())
        text = text[:max(0, self.limit - len(self.value) + hi - lo)]
        self.value = self.value[:lo] + text + self.value[hi:]
        self.cursor = self.anchor = lo + len(text)
        self.typed = time.monotonic() if text else None

    def handle(self, key, app):
        name = key.name
        if self.picking and name not in ("BACKSPACE", "DELETE"):
            return original(key, app)
        shifted = name.startswith("SHIFT+")
        direction = name[6:] if shifted else name
        if name == "CTRL+A":
            self.anchor, self.cursor = 0, len(self.value)
        elif direction in ("LEFT", "RIGHT", "HOME", "END"):
            lo, hi = sorted((self.cursor, self.anchor))
            if direction == "HOME":
                self.cursor = 0
            elif direction == "END":
                self.cursor = len(self.value)
            elif not shifted and lo != hi:
                self.cursor = lo if direction == "LEFT" else hi
            else:
                self.cursor = max(0, min(len(self.value), self.cursor + (-1 if direction == "LEFT" else 1)))
            if not shifted:
                self.anchor = self.cursor
            self.typed = None
        elif name in ("BACKSPACE", "DELETE"):
            if self.anchor == self.cursor:
                self.anchor = max(0, self.cursor - 1) if name == "BACKSPACE" else min(len(self.value), self.cursor + 1)
            insert(self, "")
        elif key.char and key.char.isprintable() and name not in ("ENTER", "ESC", "TAB"):
            insert(self, key.char)
        else:
            return original(key, app)
        return True

    def display_value(self):
        if not self.secret:
            return self.value
        # A middle insertion must not reveal an unrelated final character.
        if self.peek and self.cursor and self.typed is not None and time.monotonic() - self.typed < self.PEEK:
            return "•" * (self.cursor - 1) + self.value[self.cursor - 1] + "•" * (len(self.value) - self.cursor)
        return "•" * len(self.value)

    screen.insert = MethodType(insert, screen)
    screen.handle = MethodType(handle, screen)
    screen.display_value = MethodType(display_value, screen)


def field(ui, c, screen):
    from quartermaster.ui.gfx import GOLD, SURFACE_2, TEXT
    attach(screen)
    width = c.text_width("M", ui.mono)
    count = max(1, int(620 / width))
    start = max(0, screen.cursor - count + 1)
    shown = screen.display_value()[start:start + count]
    lo, hi = sorted((screen.cursor, screen.anchor))
    lo, hi = max(start, lo), min(start + count, hi)
    if hi > lo:
        c.rect((42 + (lo - start) * width, 174, 42 + (hi - start) * width, 205), fill=SURFACE_2)
    c.text((42, 190), shown, ui.mono, TEXT, anchor="lm")
    x = 42 + (screen.cursor - start) * width
    c.line((x, 175, x, 204), fill=GOLD, width=2)

    def place(x):
        screen.cursor = screen.anchor = max(0, min(len(screen.value), start + round((x - 42) / width)))
        screen.typed = None
    for column in range(count + 1):
        x = 42 + column * width
        ui.callback((max(24, x - width / 2), 156, min(696, x + width / 2), 224),
                    lambda x=x: place(x))
