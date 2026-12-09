"""LiteUI: Quartermaster's screens laid out for the HackberryPi CM5's 4-inch 720x720 panel.

Quartermaster keeps every screen's state and every key: LiteUI only draws. A screen with a layout of its own here
(Home and Wardrive so far) is drawn at full size from the same state the CardputerZero screen reads. Every other
screen is the CardputerZero's own picture, scaled up between Lite's header and its row of keys, so nothing
Quartermaster can do is ever missing from Lite while the rest of the layouts are made.

Everything drawn as a target (a tile, a key in the bottom row) is remembered with its key, so a tap on it presses
that key.
"""

import time

from PIL import Image

from qmlite import boot
from quartermaster.logbook.tracker import WIFI
from quartermaster.ui import icons, recon_screens, screens
from quartermaster.ui.gfx import (AMBER, BAND_COLOR, BG, CYAN, FAINT, FOOTER_H, GOLD, GOLD_INK, GREEN, H, LINE,
                                  MUTED, RED, STATUS_H, SURFACE, SURFACE_2, TEXT, W, Canvas, clock, font, rssi_color)
from quartermaster.ui.screens.base import fmt_rssi, plural
from quartermaster.ui.screens.wardrive import SECURITY_COLOR, gps_wait

SIZE = 720
HEADER = 64
FOOTER = 72
BODY_TOP, BODY_BOTTOM = HEADER, SIZE - FOOTER
PAD = 16
# A hint's key, as the CardputerZero names it, and the key a tap on it presses. "F/X" and "Z/C" are the arrows
# printed on the Cardputer: here they are two targets each.
KEY_NAMES = {"OK": "ENTER", "Esc": "ESC", "Space": "SPACE", "Tab": "TAB", "Del": "BACKSPACE", "Enter": "ENTER"}
PAIRS = {"F/X": (("▲", "UP"), ("▼", "DOWN")), "Z/C": (("◀", "LEFT"), ("▶", "RIGHT")),
         "↕": (("▲", "UP"), ("▼", "DOWN")), "↔": (("◀", "LEFT"), ("▶", "RIGHT"))}


class LiteUI:
    def __init__(self, size=SIZE):
        self.size = size
        self.title = font("bold", 26)
        self.body = font("ui", 24)
        self.small = font("ui", 19)
        self.tiny = font("ui", 16)
        self.bold = font("bold", 24)
        self.mono = font("mono", 18)
        self.monob = font("monob", 18)
        self.targets = []

    # --- what the screen holds ---------------------------------------------------------------------------------

    def native(self, screen, app):
        """Whether this screen has a layout of its own here."""
        if isinstance(screen, screens.Home):
            return True
        if isinstance(screen, screens.Wardrive):
            drive = app.drive
            return drive is not None and not getattr(screen, "lora_only", False)
        return False

    def target(self, box, name):
        self.targets.append((box, name))

    # --- chrome ------------------------------------------------------------------------------------------------

    def header(self, c, app, title):
        c.rect((0, 0, self.size, HEADER - 1), fill=SURFACE)
        c.line((0, HEADER - 1, self.size, HEADER - 1), fill=LINE)
        c.paste(c.art("quartermaster-logo-dark.png", (44, 32)), (PAD, (HEADER - 32) // 2))
        right = self.size - PAD
        battery = app.hw.battery
        if battery:
            level = battery["percent"]
            color = GREEN if battery["charging"] else RED if level <= 10 else AMBER if level <= 20 else MUTED
            reading = "%d%%" % level
            c.text_right(right, (HEADER - self.small.size) // 2 - 2, reading, self.small, color)
            right -= int(c.text_width(reading, self.small)) + 10
            self._battery(c, right - 40, HEADER // 2 - 10, level, color)
            right -= 52
        fix = app.gps.snapshot()
        gps = ("GPS", GREEN) if fix.get("valid") else ("NO GPS", AMBER) if fix.get("source", "none") == "none" \
            else ("GPS…", AMBER)
        c.text_right(right, (HEADER - self.small.size) // 2 - 2, gps[0], self.small, gps[1])
        right -= int(c.text_width(gps[0], self.small)) + 16
        if app.wardriving and app.drive is not None and not app.drive.waiting:
            rec = "REC " + clock(app.drive.elapsed())
            c.text_right(right, (HEADER - self.small.size) // 2 - 2, rec, self.small, RED)
            right -= int(c.text_width(rec, self.small)) + 16
        elif getattr(app, "recon_running", False):
            c.text_right(right, (HEADER - self.small.size) // 2 - 2, "RECON", self.small, GREEN)
            right -= int(c.text_width("RECON", self.small)) + 16
        left = PAD + 56
        c.text((left, (HEADER - self.title.size) // 2 - 3), title, self.title, GOLD, width=max(40, right - left))

    def _battery(self, c, x, y, level, color):
        c.rect((x, y, x + 36, y + 20), outline=color, radius=4, width=2)
        c.rect((x + 37, y + 6, x + 40, y + 14), fill=color)
        fill = max(0, min(30, int(30 * level / 100)))
        if fill:
            c.rect((x + 3, y + 3, x + 3 + fill, y + 17), fill=color, radius=2)

    def hint_targets(self, app, screen):
        """The screen's own key hints as (cap, label, key name), the CardputerZero's words unchanged."""
        out = []
        for cap, label in screen.hints(app):
            if cap == "Letter":
                continue
            if cap in PAIRS:
                for glyph, name in PAIRS[cap]:
                    out.append((glyph, "", name))
                continue
            name = KEY_NAMES.get(cap, cap.upper() if len(cap) == 1 else None)
            if name:
                out.append((cap, label, name))
        if not any(name == "ESC" for _, _, name in out) and not isinstance(screen, (screens.Home, screens.Splash)):
            out.append(("Esc", "Back", "ESC"))
        return out

    def footer(self, c, app, screen):
        top = BODY_BOTTOM
        c.rect((0, top, self.size, self.size), fill=SURFACE)
        c.line((0, top, self.size, top), fill=LINE)
        hints = self.hint_targets(app, screen)
        if not hints:
            return
        gap, y0, y1 = 8, top + 12, self.size - 12
        room = self.size - 2 * PAD
        face = self.small
        # Too many to fit: the arrows go first (a drag scrolls), then the words get smaller, then the longest words
        # are cut, so every key stays a target.
        for attempt in range(3):
            widths = [self._chip_width(c, cap, label, face) for cap, label, _ in hints]
            if sum(widths) + gap * (len(hints) - 1) <= room:
                break
            if attempt == 0 and any(not label for _, label, _ in hints):
                hints = [hint for hint in hints if hint[1]] or hints
            else:
                face = self.tiny
        widths = [self._chip_width(c, cap, label, face) for cap, label, _ in hints]
        while sum(widths) + gap * (len(hints) - 1) > room:
            i = max(range(len(widths)), key=widths.__getitem__)
            widths[i] -= 4
        x = PAD
        for (cap, label, name), w in zip(hints, widths):
            c.rect((x, y0, x + w, y1), fill=SURFACE_2, outline=LINE, radius=10)
            cap_w = int(c.text_width(cap, self.monob)) + 16
            c.rect((x + 6, y0 + 8, x + 6 + cap_w, y1 - 8), fill=GOLD_INK, outline=GOLD, radius=6)
            c.put((x + 6 + cap_w / 2, (y0 + y1) / 2), cap, self.monob, GOLD, "mm")
            if label:
                c.put((x + cap_w + 14, (y0 + y1) / 2), c.fit(label, w - cap_w - 20, face), face, TEXT, "lm")
            self.target((x, y0, x + w, y1), name)
            x += w + gap

    def _chip_width(self, c, cap, label, face):
        w = c.text_width(cap, self.monob) + 28
        if label:
            w += c.text_width(label, face) + 14
        return int(w)

    def banner_height(self, c, app, banners):
        message = self._message(app, banners)[0]
        if not message:
            return 0
        return len(c.wrap(message, self.size - 2 * PAD - 28, self.body)[:3]) * (self.body.size + 8) + 30

    def _message(self, app, banners):
        message, color = "", AMBER
        if "drive" in banners:
            view = recon_screens.drive_alert(app)
            if view:
                message, color = view["alert"].get("label") or "Drive alert", RED
        elif "recon" in banners:
            alert = recon_screens.fresh_alert(app)
            if alert:
                message, color = alert["label"], RED
        if app.toast_text and time.monotonic() < app.toast_until:
            message, color = app.toast_text, app.toast_color
        return message, color

    def message(self, c, app, banners):
        """The alert banner or the toast of the moment, at the foot of the body, as large as it needs."""
        message, color = self._message(app, banners)
        if not message:
            return
        lines = c.wrap(message, self.size - 2 * PAD - 28, self.body)[:3]
        h = len(lines) * (self.body.size + 8) + 20
        y = BODY_BOTTOM - h - 10
        c.rect((PAD, y, self.size - PAD, y + h), fill=SURFACE, outline=color, radius=12, width=2)
        for line in lines:
            c.text((PAD + 14, y + 10), line, self.body, color)
            y += self.body.size + 8
        if banners:
            self.target((PAD, BODY_BOTTOM - h - 10, self.size - PAD, BODY_BOTTOM - 10), "BACKSPACE")

    # --- screens -----------------------------------------------------------------------------------------------

    def home(self, c, app, screen, bottom=BODY_BOTTOM):
        cols, gap = 2, 12
        rows = (len(screen.TILES) + cols - 1) // cols
        tw = (self.size - 2 * PAD - gap * (cols - 1)) // cols
        th = (bottom - BODY_TOP - 2 * 12 - gap * (rows - 1)) // rows
        for i, (letter, label, icon) in enumerate(screen.TILES):
            x = PAD + (i % cols) * (tw + gap)
            y = BODY_TOP + 12 + (i // cols) * (th + gap)
            selected = i == screen.index
            text, color = screen.subtitle(label, app)
            live = (label == "Wardrive" and app.wardriving) or (label == "Recon" and app.recon_running)
            c.rect((x, y, x + tw, y + th), fill=SURFACE_2 if selected else SURFACE,
                   outline=GOLD if selected else LINE, radius=16, width=3 if selected else 1)
            compact = th < 128
            size = 34 if compact else 40
            ink = color if live else (GOLD if selected else TEXT)
            name = "record" if live and label == "Wardrive" else icon
            if compact:
                icons.draw(c, name, x + 16, y + (th - size) // 2, size, ink)
                left = x + 24 + icons.width(name, size)
                c.text((left, y + th // 2 - 32), label, self.bold, TEXT, width=x + tw - 58 - left)
                c.text((left, y + th // 2 + 4), text, self.small, color, width=x + tw - 16 - left)
            else:
                icons.draw(c, name, x + 18, y + 18, size, ink)
                c.text((x + 18, y + th - 74), label, self.bold, TEXT, width=tw - 30)
                c.text((x + 18, y + th - 40), text, self.small, color, width=tw - 30)
            cap = (x + tw - 50, y + 14, x + tw - 14, y + 50)
            c.rect(cap, fill=GOLD_INK if selected else BG, outline=GOLD if selected else LINE, radius=8)
            c.put(((cap[0] + cap[2]) / 2, (cap[1] + cap[3]) / 2), letter, self.monob, GOLD if selected else MUTED,
                  "mm")
            self.target((x, y, x + tw, y + th), letter)

    def wardrive(self, c, app, screen, bottom=BODY_BOTTOM):
        drive = app.drive
        s = drive.status()
        y = BODY_TOP + 14
        if s["waiting_for_fix"]:
            c.text((PAD, y + 20), "Waiting for GPS fix", font("bold", 34), AMBER)
            y += 80
            for line in c.wrap(" ".join(gps_wait(app, s)), self.size - 2 * PAD, self.body):
                c.text((PAD, y), line, self.body, MUTED)
                y += self.body.size + 10
            y += 16
            for line in ("Radios are warming up. Nothing is counted yet.",
                         "The timer, the counters and the log start at the fix."):
                c.text((PAD, y), line, self.small, FAINT)
                y += self.small.size + 8
            return
        stopped = s.get("ble_error") and s["ble_error"] != "Bluetooth discovery is starting"
        off = "BT: NODES ONLY" if s.get("ble_nodes") else "BLUETOOTH OFF"
        cells = [("WI-FI", s["wifi"], GOLD), (off, s["ble"], AMBER) if stopped else ("BLUETOOTH", s["ble"], CYAN),
                 ("LOGGED", s["rows"], GREEN)]
        if s.get("aircraft") is not None:
            cells.append(("AIRCRAFT", s["aircraft"], TEXT))
        elif s.get("mesh") is not None:
            cells.append(("MESH", s["mesh"], CYAN))
        else:
            cells.append(("TIME", None, GOLD))
        cw, ch, gap = (self.size - 2 * PAD - 12) // 2, 112, 12
        for i, (label, value, color) in enumerate(cells):
            x, yy = PAD + (i % 2) * (cw + gap), y + (i // 2) * (ch + gap)
            c.rect((x, yy, x + cw, yy + ch), fill=SURFACE, radius=14)
            c.text((x + 16, yy + 10), label, self.tiny, MUTED)
            text = clock(s["elapsed"]) if value is None else "{:,}".format(value)
            size = 58 if len(text) <= 6 else 48 if len(text) <= 8 else 40
            c.put((x + 16, yy + ch - 12), text, font("display", size), color, "ls")
        y += 2 * ch + gap + 14
        x = PAD
        for band in ("2.4", "5", "6"):
            x += c.pill(x, y, "%s GHz %d" % (band, s["bands"].get(band, 0)), self.monob, BG, BAND_COLOR[band],
                        height=30, radius=8, pad=10) + 8
        watch = s.get("watch")
        quiet = recon_screens.quiet_text(drive.watch)
        if quiet:
            x += c.pill(x, y, "Q " + quiet, self.monob, BG, MUTED, height=30, radius=8, pad=10) + 8
        elif watch and watch["alerts"]:
            x += c.pill(x, y, "!%d" % watch["alerts"], self.monob, BG, RED if watch["urgent"] else AMBER,
                        height=30, radius=8, pad=10) + 8
        nodes = sum(1 for a in s["adapters"] if a.get("method") == "node")
        radios = " + ".join(plural(n, w) for n, w in ((len(s["adapters"]) - nodes, "radio"), (nodes, "node")) if n) \
            or "0 radios"
        if self.size - PAD - c.text_width(radios, self.small) > x:
            c.text_right(self.size - PAD, y + 3, radios, self.small, MUTED)
        y += 44
        warning = screen.warning(app, s)
        if warning:
            c.text((PAD, y), warning[0], self.small, warning[1], width=self.size - 2 * PAD)
            y += self.small.size + 12
        row = 40
        devices = drive.tracker.recent(max(0, (bottom - 8 - y) // row), screen.KINDS[screen.filter])
        for device in devices:
            wifi = device.kind == WIFI
            tag = (device.band or "?") if wifi else "BT"
            tint = BAND_COLOR.get(device.band, GOLD) if wifi else CYAN
            c.rect((PAD, y + 4, PAD + 46, y + 32), fill=tint, radius=6)
            c.put((PAD + 23, y + 18), tag, self.monob, BG, "mm")
            name = device.name or ("(hidden)" if wifi else device.mac)
            c.text((PAD + 58, y + 4), name, self.body, FAINT if device.ignored else TEXT if device.name else MUTED,
                   width=360)
            if device.ignored:
                c.text((440, y + 8), "IGNORED", self.mono, FAINT)
            elif wifi:
                c.text((440, y + 8), device.security, self.mono, SECURITY_COLOR.get(device.security, MUTED))
                c.text_right(600, y + 8, "ch%s" % (device.channel or "?"), self.mono, MUTED)
            c.text_right(self.size - PAD, y + 8, fmt_rssi(device.rssi) if device.rssi is not None else "",
                         self.mono, rssi_color(device.rssi))
            y += row
        if not devices:
            c.text_center(self.size // 2, y + 30, "Listening…", self.body, MUTED)

    def scaled(self, c, picture):
        """Quartermaster's own picture of the screen, without its status bar and key row, which Lite draws itself."""
        from quartermaster.ui import gfx
        k = picture.width / gfx.W
        content = picture.crop((0, round((STATUS_H + 1) * k), picture.width, round((gfx.H - FOOTER_H) * k)))
        room_w, room_h = self.size, BODY_BOTTOM - BODY_TOP
        scale = min(room_w / content.width, room_h / content.height)
        if abs(scale - 1) < 0.02:
            c.paste(content.crop((0, 0, min(content.width, room_w), min(content.height, room_h))),
                    (max(0, (room_w - content.width) // 2), BODY_TOP))
            return
        shown = content.resize((int(content.width * scale), int(content.height * scale)), Image.Resampling.LANCZOS)
        c.paste(shown, ((self.size - shown.width) // 2, BODY_TOP + (room_h - shown.height) // 2))

    # --- a frame -----------------------------------------------------------------------------------------------

    def render(self, app, picture, banners):
        """The whole frame. `picture` is what the CardputerZero would show now, modal and banners included."""
        self.targets = []
        screen = app.screen
        if isinstance(screen, screens.Splash):
            started = screen.started
            t = 0.0 if started is None else min(1.0, (time.monotonic() - started) / boot.SECONDS)
            return boot.frame(t, self.size)
        c = Canvas((self.size, self.size))
        under = next(s for s in reversed(app.stack) if not isinstance(s, screens.Modal))
        modal = screen is not under
        title = getattr(under, "short_title", "") or under.title or "Quartermaster"
        self.header(c, app, "Quartermaster" if isinstance(under, screens.Home) else title.title()
                    if title.isupper() else title)
        if not modal and self.native(screen, app):
            if isinstance(screen, screens.Home):
                self.home(c, app, screen, BODY_BOTTOM - self.banner_height(c, app, banners))
            else:
                self.wardrive(c, app, screen, BODY_BOTTOM - self.banner_height(c, app, banners))
            self.message(c, app, banners)
        else:
            self.scaled(c, picture)
        self.footer(c, app, screen)
        return c.image

    def notice(self, text):
        c = Canvas((self.size, self.size))
        c.rect((0, 0, self.size, HEADER - 1), fill=SURFACE)
        c.text((PAD, (HEADER - self.title.size) // 2 - 3), "Quartermaster Lite", self.title, GOLD)
        y = self.size // 2 - 40
        for line in c.wrap(text, self.size - 2 * PAD, self.body):
            c.text_center(self.size // 2, y, line, self.body, TEXT)
            y += self.body.size + 10
        return c.image
