"""Compose the 720×720 Hackberry screen using Quartermaster state and its existing key actions."""

import time

from PIL import Image

from qmlite import boot, compass
from quartermaster.logbook.tracker import WIFI
from quartermaster.ui import icons, recon_screens, screens
from quartermaster.ui.gfx import (AMBER, BAND_COLOR, BG, CYAN, FAINT, FOOTER_H, GOLD, GOLD_INK, GREEN, LINE,
                                  MUTED, RED, STATUS_H, SURFACE, SURFACE_2, TEXT, Canvas, clock, font, mix, rssi_color)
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
        c.line((20, HEADER - 1, self.size - 20, HEADER - 1), fill=LINE)
        c.paste(c.art("quartermaster-logo-dark.png", (48, 35)), (20, 13))
        right = self.size - 20
        battery = app.hw.battery
        if battery:
            level = battery["percent"]
            color = GREEN if battery["charging"] else RED if level <= 10 else AMBER if level <= 20 else TEXT
            self._battery(c, right - 40, 21, level, color)
            reading = "%d%%" % level
            c.put((right - 50, 31), reading, self.monob, color, "rm")
            right -= 70 + int(c.text_width(reading, self.monob))
        fix = app.gps.snapshot()
        gps = ("GPS", GREEN) if fix.get("valid") else ("NO GPS", AMBER) if fix.get("source", "none") == "none" \
            else ("GPS…", AMBER)
        c.put((right, 31), gps[0], self.monob, gps[1], "rm")
        right -= int(c.text_width(gps[0], self.monob)) + 12
        c.rect((right - 9, 27, right, 36), fill=gps[1], radius=5)
        right -= 26
        if app.wardriving and app.drive is not None and not app.drive.waiting:
            rec = "REC " + clock(app.drive.elapsed())
            c.put((right, 31), rec, self.monob, RED, "rm")
            right -= int(c.text_width(rec, self.monob)) + 16
        elif getattr(app, "recon_running", False):
            c.put((right, 31), "RECON", self.monob, GREEN, "rm")
            right -= int(c.text_width("RECON", self.monob)) + 16
        c.text((82, 30), title, self.title, GOLD if title == "Quartermaster" else TEXT, width=right - 82, anchor="lm")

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
        if isinstance(screen, screens.Home):
            out.append(("Esc", "Quit", "ESC"))
        return out

    def footer(self, c, app, screen):
        top = BODY_BOTTOM
        c.rect((0, top, self.size, self.size), fill=SURFACE)
        c.line((0, top, self.size, top), fill=LINE)
        hints = self.hint_targets(app, screen)
        if not hints:
            return
        gap, y0, y1 = 10, top + 9, self.size - 9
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
        x = (self.size - sum(widths) - gap * (len(hints) - 1)) // 2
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
        # The core's Home.handle moves vertically by COLUMNS. Mirror that exact grid for touch and the trackpad.
        cols, gap, margin = screen.COLUMNS, 12, 20
        rows = (len(screen.TILES) + cols - 1) // cols
        tw = (self.size - 2 * margin - gap * (cols - 1)) // cols
        first = BODY_TOP + 14
        if bottom - first >= 520:
            self.summary(c, app, first)
            first += 218
        th = (bottom - first - 12 - gap * (rows - 1)) // rows
        for i, (letter, label, icon) in enumerate(screen.TILES):
            x = margin + (i % cols) * (tw + gap)
            y = first + (i // cols) * (th + gap)
            selected = i == screen.index
            text, color = screen.subtitle(label, app)
            live = (label == "Wardrive" and app.wardriving) or (label == "Recon" and app.recon_running)
            fill = mix(c.hue(GOLD), c.hue(SURFACE), .12) if selected else SURFACE
            c.rect((x, y, x + tw - 1, y + th - 1), fill=fill, outline=GOLD if selected else LINE,
                   radius=16, width=2 if selected else 1)
            ink = color if live else (GOLD if selected else TEXT)
            name = "record" if live and label == "Wardrive" else icon
            size = 34 if icon == "node" else 40
            icons.draw(c, name, x + 14, y + 19, size, ink)
            cap = (x + tw - 42, y + 15, x + tw - 14, y + 43)
            c.rect(cap, fill=GOLD if selected else SURFACE_2, radius=7)
            c.put((x + tw - 28, y + 29), letter, font("monob", 16), BG if selected else MUTED, "mm")
            c.text((x + 14, y + th - 55), label, font("bold", 22), TEXT, width=tw - 26, anchor="lm")
            face = font("ui", 16 if c.text_width(text, font("ui", 16)) <= tw - 24 else 14)
            c.text((x + 14, y + th - 25), text, face, color, width=tw - 24, anchor="lm")
            self.target((x, y, x + tw - 1, y + th - 1), letter)

    def summary(self, c, app, top):
        fix = app.gps.snapshot()
        ready = fix.get("valid")
        waiting = app.wardriving and app.drive.waiting
        recording = app.wardriving and not waiting
        radios = len(app.hw.adapters) + len(app.nodes.in_use())
        source = fix.get("source", "none")
        status, title, color = "STANDBY", "Ready to record", GOLD
        if recording:
            status, title, color = "RECORDING", "Drive in progress", RED
            if not ready:
                title, color = "GPS fix lost", AMBER
        elif app.recon_running:
            status, title, color = "RECON", "Recon is active", GREEN
        elif app.cfg.get("gps_source") == "off":
            status, title, color = "STANDBY", "GPS is off", AMBER
        elif waiting or not ready:
            status, title, color = ("WAITING" if waiting else "STANDBY"), "Waiting for GPS", AMBER
        elif app.hw.stalled:
            title, color = "Check adapter", AMBER
        satellites = fix.get("satellites")
        detail = plural(satellites, "satellite") if satellites is not None else "GPS fix" if ready else \
            "No receiver" if source in (None, "", "none") else "Searching"
        hardware = plural(radios, "radio") if radios else "No Wi-Fi radio"
        c.paste(compass.masthead(c), (20, top))
        c.rect((20, top, 699, top + 199), outline=LINE, radius=0)
        c.rect((46, top + 36, 70, top + 39), fill=color, radius=2)
        c.put((82, top + 37), status, font("monob", 17), color, "lm")
        c.text((44, top + 93), title, font("display", 43), TEXT, width=403, anchor="lm")
        c.text((46, top + 151), detail + "   /   " + hardware, font("ui", 20), MUTED, width=394, anchor="lm")

    def wardrive(self, c, app, screen, bottom=BODY_BOTTOM):
        drive = app.drive
        s = drive.status()
        y = BODY_TOP + 14
        if s["waiting_for_fix"]:
            c.paste(compass.masthead(c), (20, y))
            c.rect((20, y, 699, y + 199), outline=LINE)
            c.put((46, y + 40), "GPS   /   STANDBY", self.monob, AMBER, "lm")
            c.put((44, y + 92), "Waiting for a fix", font("display", 42), TEXT, "lm")
            c.put((46, y + 149), "Recording has not started", self.body, MUTED, "lm")
            y += 222
            for text, color in zip(gps_wait(app, s), (TEXT, MUTED)):
                for line in c.wrap(text, 640, self.body)[:2]:
                    if y + 34 <= bottom:
                        c.text((28, y), line, self.body, color)
                        y += 34
                y += 8
            if y + 72 < bottom:
                c.line((24, y + 6, 695, y + 6), fill=LINE)
                c.text((28, y + 26), "The timer, counters and log start with a valid fix.", self.small, GOLD)
            return
        stopped = s.get("ble_error") and s["ble_error"] != "Bluetooth discovery is starting"
        off = "NODES ONLY" if s.get("ble_nodes") else "BT OFF"
        cells = [("WI-FI", s["wifi"], GOLD), (off, s["ble"], AMBER) if stopped else ("BLUETOOTH", s["ble"], CYAN),
                 ("LOGGED", s["rows"], GREEN)]
        for i, (label, value, color) in enumerate(cells):
            x = 20 + i * 230
            c.rect((x, y, x + 219, y + 114), fill=SURFACE, outline=LINE, radius=14)
            c.rect((x + 17, y + 18, x + 22, y + 34), fill=color, radius=2)
            c.put((x + 32, y + 26), label, font("monob", 17), MUTED, "lm")
            text = "{:,}".format(value)
            face = next((font("display", size) for size in (56, 49, 42, 36, 30, 24)
                         if c.text_width(text, font("display", size)) <= 190), font("display", 20))
            c.text((x + 15, y + 73), text, face, color, width=191, anchor="lm")
        y += 137
        bands = [(b, s["bands"].get(b, 0)) for b in ("2.4", "5", "6")]
        total = sum(n for _, n in bands)
        cursor = 20
        c.rect((20, y, 699, y + 6), fill=LINE, radius=3)
        for i, (band, count) in enumerate(bands):
            tint = BAND_COLOR[band]
            x = 20 + i * 230
            end = cursor + round(680 * count / total) if total else cursor
            if end - cursor >= 3:
                c.rect((cursor, y, min(end - 3, 699), y + 6), fill=tint, radius=3)
            cursor = end
            c.rect((x, y + 27, x + 9, y + 36), fill=tint, radius=5)
            c.put((x + 20, y + 31), band + " GHz", self.mono, MUTED, "lm")
            c.text((x + 112, y + 31), "{:,}".format(count), self.monob, TEXT, width=102, anchor="lm")
        y += 58
        watch = s.get("watch")
        quiet = recon_screens.quiet_text(drive.watch)
        fields = []
        if quiet:
            fields.append(("Quiet " + quiet, MUTED))
        elif watch and watch["alerts"]:
            fields.append((plural(watch["alerts"], "alert"), RED if watch["urgent"] else AMBER))
        for name in ("mesh", "aircraft"):
            if s.get(name) is not None:
                fields.append(("{:,} {}".format(s[name], name), CYAN if name == "mesh" else TEXT))
        nodes = sum(1 for a in s["adapters"] if a.get("method") == "node")
        radios = " + ".join(plural(n, w) for n, w in ((len(s["adapters"]) - nodes, "radio"), (nodes, "node")) if n)
        fields.append((radios or "0 radios", MUTED))
        c.rect((20, y, 699, y + 38), fill=SURFACE_2, radius=9)
        widths = [c.text_width(t, self.small) + 22 for t, _ in fields]
        for i, (text, color) in enumerate(fields):
            x = 20 + round(sum(widths[:i]) * 680 / sum(widths))
            width = round(widths[i] * 680 / sum(widths))
            if i:
                c.line((x, y + 10, x, y + 28), fill=FAINT)
            c.text((x + width // 2, y + 19), text, self.small, color, width=width - 12, anchor="mm")
        y += 54
        warning = screen.warning(app, s)
        if warning:
            c.text((20, y), warning[0], self.small, warning[1], width=680)
            y += self.small.size + 12
        heading = {"all": "RECENT", "wifi": "WI-FI", "ble": "BLUETOOTH"}.get(screen.filter, "RECENT")
        for x, title, align in ((20, heading, "lm"), (402, "SECURITY", "lm"), (580, "CH", "rm"), (699, "dBm", "rm")):
            c.put((x, y + 12), title, font("monob", 16), MUTED, align)
        y += 33
        row = 45
        limit = max(0, (bottom - y) // row)
        devices = drive.tracker.recent(limit, screen.KINDS[screen.filter]) if limit else []
        for device in devices:
            wifi = device.kind == WIFI
            tag = (device.band or "?") if wifi else "BT"
            tint = BAND_COLOR.get(device.band, GOLD) if wifi else CYAN
            c.line((20, y, 699, y), fill=LINE)
            c.rect((20, y + 8, 71, y + 37), fill=mix(c.hue(tint), c.hue(BG), .16), radius=7)
            c.put((46, y + 22), tag, self.monob, tint, "mm")
            name = device.name or ("(hidden)" if wifi else device.mac)
            c.text((84, y + 22), name, font("ui", 21), FAINT if device.ignored else TEXT if device.name else MUTED,
                   width=303, anchor="lm")
            if device.ignored:
                c.put((402, y + 22), "IGNORED", self.mono, FAINT, "lm")
            elif wifi:
                c.text((402, y + 22), device.security, self.mono, SECURITY_COLOR.get(device.security, MUTED),
                       width=105, anchor="lm")
                c.text((580, y + 22), str(device.channel or "?"), self.mono, MUTED, width=60, anchor="rm")
            if device.rssi is not None:
                ink = rssi_color(device.rssi)
                c.put((652, y + 22), fmt_rssi(device.rssi), self.monob, ink, "rm")
                for i, threshold in enumerate((-100, -85, -70, -55)):
                    x = 663 + 10 * i
                    c.rect((x, y + 23 - 5 * i, x + 6, y + 32), fill=ink if device.rssi >= threshold else LINE, radius=1)
            y += row
        if not devices and limit:
            c.text_center(self.size // 2, y + 10, "Listening…", self.body, MUTED)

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
