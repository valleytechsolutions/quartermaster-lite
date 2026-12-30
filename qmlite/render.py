"""Compose the 720×720 Hackberry screen using Quartermaster state and its existing key actions."""

import time

from PIL import Image

from qmlite import boot, compass, home_icons, controls, audio, keyboard
from quartermaster.logbook.tracker import WIFI
from quartermaster.ui import icons, radio_screens, recon_screens, screens
from quartermaster.ui.screens import homewifi
from quartermaster.ui.gfx import (AMBER, BAND_COLOR, BG, CYAN, FAINT, FOOTER_H, GOLD, GREEN, LINE,
                                  MUTED, RED, STATUS_H, SURFACE, SURFACE_2, TEXT, Canvas, clock, font, mix, rssi_color)
from quartermaster.ui.keys import Key
from quartermaster.ui.screens.base import TOP, fmt_rssi, plural
from quartermaster.ui.screens.dialogs import Confirm, Picker, TextInput
from quartermaster.ui.screens.settings import Settings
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
        self.view = None
        self.bindings = {}
        self.scroll = None
        self.callbacks = {}
        self.focus = keyboard.Focus()

    # --- what the screen holds ---------------------------------------------------------------------------------

    def native(self, screen, app):
        """Whether this screen has a layout of its own here."""
        if isinstance(screen, screens.Home):
            return True
        if isinstance(screen, (Settings, radio_screens.RadioMenu, homewifi.HomeWifi, screens.Hardware, Picker, audio.Speakers, keyboard.Controls) + controls.NATIVE):
            return True
        if isinstance(screen, screens.Wardrive):
            drive = app.drive
            return drive is not None and not getattr(screen, "lora_only", False)
        return False

    def target(self, box, name):
        self.targets.append((box, name))

    def callback(self, box, callback):
        name = "ACTION_%x_%d" % (id(self.view), len(self.callbacks))
        self.callbacks[name] = callback
        self.target(box, name)

    # --- chrome ------------------------------------------------------------------------------------------------

    def header(self, c, app, title, back=False):
        c.line((20, HEADER - 1, self.size - 20, HEADER - 1), fill=LINE)
        if back:
            c.rect((10, 7, 116, 56), fill=SURFACE_2, outline=LINE, radius=13)
            c.line((35, 21, 24, 31, 35, 41), fill=GOLD, width=3)
            c.put((45, 31), "Back", self.small, TEXT, "lm")
            self.target((0, 0, 121, 63), "ESC")
        else:
            c.paste(c.art("quartermaster-logo-dark.png", (48, 35)), (20, 13))
        right = self.size - 90
        c.rect((650, 8, 710, 56), fill=SURFACE_2, outline=LINE, radius=12)
        c.put((680, 30), "•••", self.small, TEXT, "mm")
        self.callback((650, 8, 710, 56), lambda: controls.actions(self, app, self.view))
        battery = app.hw.battery
        if battery:
            level = battery["percent"]
            color = GREEN if battery["charging"] else RED if level <= 10 else AMBER if level <= 20 else TEXT
            self._battery(c, right - 40, 21, level, color)
            reading = ("+" if battery["charging"] else "") + "%d%%" % level
            c.put((right - 50, 31), reading, self.monob, color, "rm")
            right -= 70 + int(c.text_width(reading, self.monob))
        fix = app.gps.snapshot()
        gps = ("GPS", GREEN) if fix.get("valid") else ("NO GPS", AMBER) if fix.get("source", "none") == "none" \
            else ("GPS…", AMBER)
        c.put((right, 31), gps[0], self.monob, gps[1], "rm")
        right -= int(c.text_width(gps[0], self.monob)) + 12
        c.rect((right - 9, 27, right, 36), fill=gps[1], radius=5)
        right -= 26
        if back and app.wardriving and app.drive is not None and not app.drive.waiting:
            rec = "REC " + clock(app.drive.elapsed())
            c.put((right, 31), rec, self.monob, RED, "rm")
            right -= int(c.text_width(rec, self.monob)) + 16
        elif getattr(app, "recon_running", False):
            c.put((right, 31), "RECON", self.monob, GREEN, "rm")
            right -= int(c.text_width("RECON", self.monob)) + 16
        if back:
            c.text((130, 30), title, self.title, TEXT, width=right - 130, anchor="lm")
        else:
            wordmark = font("display", 29)
            c.text((80, 31), title, wordmark, TEXT, width=right - 80, anchor="lm")
            suffix = 94 + c.text_width(title, wordmark)
            if suffix + 58 < right:
                c.put((suffix, 33), "L I T E", font("monob", 14), GOLD, "lm")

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
        y = BODY_TOP + 14 if isinstance(app.screen, screens.Home) else BODY_BOTTOM - h - 10
        c.rect((PAD, y, self.size - PAD, y + h), fill=SURFACE, outline=color, radius=12, width=2)
        c.image.info.pop("idle_dial", None)
        c.image.info.pop("idle_symbols", None)
        self.target((PAD, y, self.size - PAD, y + h), "BACKSPACE" if banners else "NOTICE")
        for line in lines:
            c.text((PAD + 14, y + 10), line, self.body, color)
            y += self.body.size + 8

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
        th = (bottom - first - 18 - gap * (rows - 1)) // rows
        symbols = []
        ground, surface, type_ink, brass = (c.hue(v) for v in (BG, SURFACE, TEXT, GOLD))
        for i, (letter, label, icon) in enumerate(screen.TILES):
            x = margin + (i % cols) * (tw + gap)
            y = first + (i // cols) * (th + gap)
            selected = i == screen.index
            text, color = screen.subtitle(label, app)
            live = (label == "Wardrive" and app.wardriving) or (label == "Recon" and app.recon_running)
            if live and label == "Wardrive" and not app.drive.waiting:
                text = "In progress"
            if label == "Settings" and getattr(app, "utilities", None) is not None:
                text = "System & app"
            center = x + tw//2
            paper = mix(brass, surface, .105) if selected else surface
            ink = c.hue(color) if live else type_ink
            edge = mix(c.hue(LINE), surface, .84)
            c.paste(home_icons.plate(tw, th, ground, paper, edge, brass, selected), (x, y))
            c.put((x + tw - 17, y + 17), letter, font("monob", 15), GOLD if selected else MUTED, "mm")
            name = "record" if live and icon == "wifi" else icon
            sx = center - home_icons.SIZE[0]//2
            sy = y + (th - 76 - home_icons.SIZE[1])//2 + 8
            symbol = home_icons.Symbol(sx, sy, i, name, paper, ink, brass)
            symbols.append(symbol)
            c.paste(symbol.draw(), (sx, sy))
            caption = "Nodes" if icon == "node" else label
            c.text((center, y + th - 62), caption, self.bold, GOLD if selected else TEXT, width=tw-14, anchor="mm")
            face = font("ui", 17 if c.text_width(text, font("ui", 17)) <= tw-16 else 15)
            c.text((center, y + th - 30), text, face, color if color != MUTED or not selected else TEXT,
                   width=tw-14, anchor="mm")
            self.target((x, y, x + tw - 1, y + th - 1), letter)
        if "idle_dial" in c.image.info:
            c.image.info["idle_symbols"] = tuple(symbols)

    def summary(self, c, app, top):
        fix = app.gps.snapshot()
        ready = fix.get("valid")
        waiting = app.wardriving and app.drive.waiting
        recording = app.wardriving and not waiting
        radios = len(app.hw.adapters) + len(app.nodes.in_use())
        source = fix.get("source", "none")
        status, title, color = "STANDBY", "Ready to record", GOLD
        if recording:
            self.live_card(c, app, top, ready)
            return
        elif app.recon_running:
            status, title, color = "RECON", "Recon is active", GREEN
        elif app.cfg.get("gps_source") == "off":
            status, title, color = "STANDBY", "GPS is off", AMBER
        elif waiting:
            status, title, color = "WARDRIVE  /  STANDBY", "Waiting for a fix", AMBER
        elif not ready:
            title, color = "Waiting for GPS", AMBER
        elif app.hw.stalled:
            title, color = "Check adapter", AMBER
        satellites = fix.get("satellites")
        detail = plural(satellites, "satellite") if satellites is not None else "GPS fix" if ready else \
            "No receiver" if source in (None, "", "none") else "Searching"
        hardware = plural(radios, "radio") if radios else "No Wi-Fi radio"
        c.paste(compass.masthead(c), (20, top))
        if not app.wardriving and not app.recon_running:
            compass.mark_idle(c, 20, top)
        c.line((20, top + 199, 699, top + 199), fill=LINE)
        c.rect((39, top + 40, 65, top + 43), fill=color, radius=2)
        c.put((77, top + 41), status, font("monob", 17), color, "lm")
        c.text((37, top + 96), title, font("display", 46), TEXT, width=420, anchor="lm")
        c.text((40, top + 151), detail + "   /   " + hardware, font("ui", 20), MUTED, width=410, anchor="lm")

    def live_card(self, c, app, top, ready):
        """Read the existing counters. Never query radios or the filesystem from Home."""
        drive = app.drive
        totals = drive.tracker.summary()
        c.rect((20, top, 699, top + 199), fill=SURFACE, outline=LINE, radius=18)
        c.rect((43, top + 28, 55, top + 40), fill=RED, radius=6)
        c.put((69, top + 34), "CURRENT WARDRIVE", self.monob, TEXT, "lm")
        c.put((679, top + 34), clock(drive.elapsed()), font("monob", 24), TEXT, "rm")
        c.line((44, top + 61, 675, top + 61), fill=LINE)
        for i, (label, number, ink) in enumerate((("Wi-Fi", totals["wifi"], GOLD),
                                                 ("Bluetooth", totals["ble"], CYAN),
                                                 ("Logged", drive.rows, GREEN))):
            x = 44 + i * 217
            c.text((x, top + 99), format(number, ","), font("display", 36), ink, width=198, anchor="lm")
            c.put((x, top + 135), label, self.small, MUTED, "lm")
        c.put((44, top + 173), "GPS fix" if ready else "GPS fix lost", self.small, GREEN if ready else AMBER, "lm")
        c.put((675, top + 173), "View session  ›", self.small, TEXT, "rm")
        self.target((20, top, 699, top + 199), "W")

    def wardrive(self, c, app, screen, bottom=BODY_BOTTOM):
        drive = app.drive
        s = drive.status()
        screen.notices(app, s)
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
        for index, (value, label) in enumerate(screen.LABEL.items()):
            left = 20 + index * 230
            def choose(value=value):
                screen.filter = value
                app.change("live_list", value)
            controls.button(self, c, (left, y, left + 219, y + 43), label, choose,
                            GOLD if screen.filter == value else MUTED)
        y += 55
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
        self.targets, self.bindings, self.scroll, self.callbacks = [], {}, None, {}
        self.core_info = None
        screen = self.view = app.screen
        if isinstance(screen, screens.Splash):
            started = screen.started
            t = 0.0 if started is None else min(1.0, (time.monotonic() - started) / boot.SECONDS)
            return boot.frame(t, self.size)
        c = Canvas((self.size, self.size))
        under = next(s for s in reversed(app.stack) if not isinstance(s, screens.Modal))
        modal = screen is not under
        title = screen.title if isinstance(screen, (Picker,) + controls.NATIVE) else getattr(under, "short_title", "") or under.title or "Quartermaster"
        self.header(c, app, "Quartermaster" if isinstance(screen, screens.Home) else title.title()
                    if title.isupper() else title, back=modal or not isinstance(screen, screens.Home))
        if self.native(screen, app) and (not modal or isinstance(screen, (Picker,) + controls.NATIVE)):
            if isinstance(screen, screens.Home):
                self.home(c, app, screen, self.size)
            elif isinstance(screen, Picker):
                self.picker(c, screen)
            elif isinstance(screen, Settings):
                self.settings(c, app, screen)
            elif isinstance(screen, radio_screens.RadioMenu):
                self.radios(c, app, screen)
            elif isinstance(screen, homewifi.HomeWifi):
                self.networks(c, app, screen)
            elif isinstance(screen, screens.Hardware):
                self.hardware(c, app, screen)
            elif isinstance(screen, controls.NATIVE):
                controls.render(self, c, app, screen)
            elif isinstance(screen, audio.Speakers):
                audio.render(self, c, app, screen)
            elif isinstance(screen, keyboard.Controls):
                keyboard.render(self, c)
            else:
                self.wardrive(c, app, screen, BODY_BOTTOM - self.banner_height(c, app, banners))
            self.message(c, app, banners)
        else:
            self.scaled(c, picture)
            info = self.core_info = picture.info.get("list_scroll")
            if info and info[0] is screen:
                _, count, visible, x, y0, y1 = info
                k = self.size / 320
                top = BODY_TOP + round(y0 * k) - round((STATUS_H + 1) * k)
                bottom = min(BODY_BOTTOM - 4, BODY_TOP + round(y1 * k) - round((STATUS_H + 1) * k))
                self.scrollbar(c, screen, count, visible, top, bottom)
        if not isinstance(screen, screens.Home):
            if not self.native(screen, app):
                self.panel_targets(screen, app)
            # Secondary actions live in the header menu. The body controls activate directly.
        self.focus.draw(self, c)
        return c.image

    def row_target(self, box, index, action="ENTER"):
        name = "TAP_%x_%d" % (id(self.view), len(self.bindings))
        self.bindings[name] = ("index", index, action)
        self.target(box, name)

    def picker(self, c, screen):
        screen.VISIBLE = 10
        screen.clamp(len(screen.options), screen.VISIBLE)
        for row, (_, label, detail) in enumerate(screen.options[screen.top:screen.top + screen.VISIBLE]):
            y = 120 + row * 50
            selected = screen.index == screen.top + row
            c.rect((18, y, self.size - 42, y + 44), fill=SURFACE_2 if selected else SURFACE,
                   outline=GOLD if selected else LINE, radius=8)
            c.text((30, y + 11), label, self.small, TEXT, width=500)
            if detail:
                c.text((self.size - 60, y + 12), detail, self.tiny, MUTED, width=130, anchor="ra")
            self.row_target((18, y, self.size - 42, y + 44), screen.top + row)
        self.scrollbar(c, screen, len(screen.options), screen.VISIBLE, 120, 620)

    def scrollbar(self, c, screen, count, visible, top, bottom):
        if count <= visible or bottom <= top:
            return
        left, right = self.size - 35, self.size - 5
        height = max(36, (bottom - top) * visible / count)
        y = top + (bottom - top - height) * screen.top / max(1, count - visible)
        c.rect((self.size - 18, top, self.size - 11, bottom), fill=LINE, radius=3)
        c.rect((self.size - 23, round(y), self.size - 6, round(y + height)), fill=GOLD, radius=7)
        self.scroll = {"box": (left, top, right, bottom), "thumb": (y, height),
                       "count": count, "visible": visible, "top": screen.top,
                       "row": (bottom - top) / visible}

    def settings(self, c, app, screen):
        screen.VISIBLE = 9
        screen.skip_headers(1)
        screen.clamp(len(screen.items), screen.VISIBLE)
        top, row = 80, 52
        for offset, (name, label, choices, _) in enumerate(screen.items[screen.top:screen.top + screen.VISIBLE]):
            y = top + offset * row
            selected = screen.top + offset == screen.index
            if name is None:
                c.text((24, y + 20), label, self.small, GOLD)
                continue
            c.rect((16, y, self.size - 42, y + row - 6), fill=SURFACE_2 if selected else SURFACE,
                   outline=GOLD if selected else LINE, radius=9)
            c.text((29, y + 12), label, self.small, TEXT, width=380)
            c.text((self.size - 62, y + 12), screen.value(app, name), self.small, GOLD, width=210, anchor="ra")
            self.row_target((16, y, self.size - 42, y + row - 6), screen.top + offset)
        self.scrollbar(c, screen, len(screen.items), screen.VISIBLE, top, top + row * screen.VISIBLE)
        key, _, _, help_line = screen.items[screen.index]
        locked = screen.locked(app, key)
        detail = "Stop %s to change this setting." % locked if locked else screen.helper_words(app, key) or help_line
        for i, line in enumerate(c.wrap(detail, self.size - 52, self.small)[:3]):
            c.text((24, 568 + i * 23), line, self.small, AMBER if locked else MUTED)

    def radios(self, c, app, screen):
        shown = radio_screens.entries(app)
        visible = 4
        screen.clamp(len(shown), visible)
        descriptions = {"aircraft": "ADS-B aircraft · RTL-SDR or selected HackRF receiver",
                        "lora": "Meshtastic & MeshCore · supported USB LoRa radio",
                        "listen": "Receive audio · compatible RTL-SDR USB receiver",
                        "stick": "Receiver details, availability and health check"}
        for offset, (key, label, icon, detail) in enumerate(shown[screen.top:screen.top + visible]):
            i = screen.top + offset
            y = 84 + offset * 128
            selected = i == screen.index
            c.rect((18, y, self.size - 42, y + 112), fill=SURFACE_2 if selected else SURFACE,
                   outline=GOLD if selected else LINE, radius=14)
            icons.draw(c, icon, 35, y + 25, 38, GOLD if selected else TEXT)
            c.text((95, y + 17), label, self.bold, TEXT)
            state, color = radio_screens.value(app, key)
            c.text_right(self.size - 62, y + 22, state, self.small, color)
            c.text((95, y + 65), descriptions.get(key, detail), self.small, MUTED, width=self.size - 157)
            self.row_target((18, y, self.size - 42, y + 112), i)
        self.scrollbar(c, screen, len(shown), visible, 84, 84 + visible * 128 - 16)

    def networks(self, c, app, screen):
        service = screen.service(app)
        service.refresh()
        listed = homewifi.rows(service.view)
        screen.VISIBLE = 7
        screen.clamp(len(listed), screen.VISIBLE)
        line, color = homewifi.status_line(service.view, service.busy)
        c.text((24, 82), line, self.small, color, width=self.size - 48)
        for offset, (kind, ssid, network, saved) in enumerate(listed[screen.top:screen.top + screen.VISIBLE]):
            y = 122 + offset * 64
            selected = screen.index == screen.top + offset
            c.rect((16, y, self.size - 42, y + 57), fill=SURFACE_2 if selected else SURFACE,
                   outline=GOLD if selected else LINE, radius=10)
            words, color = homewifi.row_words(kind, network, saved, service.view.get("status"))
            c.text((28, y + 8), ssid, self.small, TEXT, width=460)
            c.text((28, y + 33), words or "Enter a network name", self.tiny, color)
            self.row_target((16, y, self.size - 42, y + 57), screen.top + offset)
            if saved is not None and saved.get("ours"):
                c.rect((570, y + 7, 665, y + 50), fill=SURFACE_2, outline=LINE, radius=8)
                c.put((618, y + 29), "Forget", self.small, MUTED, "mm")
                self.row_target((570, y + 7, 665, y + 50), screen.top + offset, "D")
        self.scrollbar(c, screen, len(listed), screen.VISIBLE, 122, 570)
        note = screen.why_not(app)
        if service.view.get("allowed") is False:
            note = "Wi-Fi permission unavailable. Check NetworkManager from Settings → Terminal."
        for i, line in enumerate(c.wrap(note or "Tap a network to join. Type its password and press Enter.",
                                        self.size - 48, self.small)[:2]):
            c.text((24, 589 + i * 24), line, self.small, MUTED)

    def hardware(self, c, app, screen):
        cards = screen.cards(app)
        for card in cards:
            if card.get("tag") == "LORA" and not getattr(app.cap, "cardputer", True):
                card["title"] = "%s for mesh nodes" % app.cap.label
                if not app.cap.found and "cap" in card.get("detail", "").lower():
                    card["detail"] = "Connect a supported USB LoRa radio."
        screen.VISIBLE = 4
        screen.top = max(0, min(screen.top, len(cards) - screen.VISIBLE))
        for i, card in enumerate(cards[screen.top:screen.top + screen.VISIBLE]):
            y = 82 + i * 134
            color = card.get("color", GOLD)
            c.rect((16, y, self.size - 42, y + 122), fill=SURFACE, outline=card.get("edge", LINE), radius=12)
            c.text((30, y + 10), card.get("tag", ""), self.tiny, color)
            c.text_right(self.size - 60, y + 10, card.get("right", ""), self.tiny, MUTED)
            c.text((30, y + 35), card.get("title", ""), self.bold, TEXT, width=self.size - 100)
            detail = card.get("detail", "")
            if card.get("bands"):
                detail = " / ".join(card["bands"]) + " GHz available" + (" · " + detail if detail else "")
            for j, line in enumerate(c.wrap(detail, self.size - 105, self.small)[:2]):
                c.text((30, y + 71 + 23 * j), line, self.small, card.get("detail_color", MUTED))
        self.scrollbar(c, screen, len(cards), screen.VISIBLE, 82, 618)

    def panel_targets(self, screen, app):
        """Project the core's rows and dialogs through the same crop as scaled()."""
        from quartermaster.ui import gfx
        k = self.size / gfx.W

        def bind(x, y, right, height, field, value, activate=True):
            start = BODY_TOP + round(y * k) - round((STATUS_H + 1) * k)
            name = "TAP_%x_%d" % (id(self.view), len(self.bindings))
            self.bindings[name] = (field, value, activate)
            self.target((round(x * k), start, round(right * k), start + round(height * k)), name)

        if isinstance(screen, Settings):
            for row, item in enumerate(screen.items[screen.top:screen.top + screen.VISIBLE]):
                if item[0] is not None:
                    bind(4, TOP + row * 15 - 1, 315, 14, "index", screen.top + row)
        elif isinstance(screen, Picker):
            for row, _ in enumerate(screen.options[screen.top:screen.top + screen.VISIBLE]):
                bind(37, 44 + row * 17, 282, 16, "index", screen.top + row)
        elif isinstance(screen, Confirm):
            # An action must still be confirmed. Touching Cancel always backs out.
            count = len(screen.labels)
            start = 36 if count == 2 else 8
            width = (320 - 2 * start - 24 - 6 * (count - 1)) // count
            for i in range(count):
                left = start + 12 + i * (width + 6)
                bind(left, 110, left + width, 19, "choice", i, False)
        elif isinstance(screen, TextInput) and screen.picking:
            for i in range(len(screen.SYMBOLS)):
                x = 32 + i % screen.COLUMNS * 16
                bind(x, 90 + i // screen.COLUMNS * 15, x + 15, 14, "cell", i)
        elif isinstance(screen, screens.Logs):
            for row, _ in enumerate(app.log_files()[screen.top:screen.top + screen.VISIBLE]):
                bind(4, screen.LIST_TOP + row * 17, 315, 16, "index", screen.top + row)
        else:
            from quartermaster.ui import node_screen, lora_screens
            from quartermaster.ui.screens.settings import IgnoreList
            from quartermaster.ui.screens.uploads import Keys, accounts
            listed = (recon_screens.MyAlerts, recon_screens.SkipList, recon_screens.DriveAlerts, IgnoreList)
            if isinstance(screen, listed) and self.core_info and self.core_info[0] is screen:
                count = self.core_info[1]
                for row in range(min(screen.VISIBLE, count - screen.top)):
                    bind(4, TOP + row * 16, 300, 15, "index", screen.top + row,
                         False if isinstance(screen, (IgnoreList, recon_screens.SkipList)) else True)
            elif isinstance(screen, node_screen.NodeMenu):
                for row in range(len(node_screen.ENTRIES)):
                    bind(4, TOP + 1 + row * node_screen.ROW, 315, node_screen.ROW - 2, "index", row)
            elif isinstance(screen, Keys):
                for row in range(len(accounts.FIELDS) + 1):
                    bind(4, TOP + row * 17, 315, 16, "index", row)
            elif isinstance(screen, recon_screens.Recon):
                if app.recon.state == "running" and getattr(screen, "devices", None):
                    y = TOP + 30 + (11 if app.recon.errors else 0)
                    for row in range(min(screen.VISIBLE, len(screen.devices) - screen.top)):
                        bind(4, y + row * 16, 300, 15, "index", screen.top + row)
                elif app.recon.state != "running":
                    from quartermaster.ui.gfx import CONTENT_BOTTOM
                    bind(4, CONTENT_BOTTOM - 25, 315, 22, "index", 0, "SPACE")
            elif isinstance(screen, lora_screens.LoraScreen):
                for row in range(min(screen.VISIBLE, len(screen._rows) - screen.top)):
                    bind(4, TOP + 10 + row * 17, 300, 16, "index", screen.top + row)

    def translate(self, keys, app):
        """A touch selects the visible row. Keep Q20 letters out of the Cardputer arrow aliases."""
        for key in keys:
            if key.name in ("F1", "MENU") and not app.screen.text_mode:
                if not key.repeat:
                    if key.name == "F1":
                        app.push(keyboard.Controls())
                    else:
                        controls.actions(self, app, app.screen)
                    app.dirty = True
                continue
            if key.name in ("TAB", "SHIFT+TAB") and not isinstance(app.screen, TextInput):
                if self.view is app.screen and not key.repeat:
                    self.focus.move(self, backwards=key.name == "SHIFT+TAB")
                    app.dirty = True
                continue
            selected = self.focus.selected(self) if self.view is app.screen else None
            if key.name == "ENTER" and selected and not isinstance(app.screen, TextInput):
                if key.repeat:
                    continue
                key = Key(selected[1])
            else:
                self.focus.reset()
            if key.name in ("LIST_TOP", "LIST_ROWS"):
                if self.view is not app.screen or self.scroll is None:
                    continue
                info = self.scroll
                screen = self.view
                maximum = max(0, info["count"] - info["visible"])
                top = int(key.char) + (screen.top if key.name == "LIST_ROWS" else 0)
                top = max(0, min(maximum, top))
                offset = getattr(screen, "index", screen.top) - screen.top
                screen.top = top
                if hasattr(screen, "index"):
                    screen.index = max(top, min(top + info["visible"] - 1, top + offset))
                if isinstance(screen, Settings):
                    # Keep a header from being selected without wrapping to the start.
                    available = [i for i in range(top, min(info["count"], top + info["visible"]))
                                 if screen.items[i][0] is not None]
                    if available:
                        screen.index = min(available, key=lambda i: abs(i - screen.index))
                app.dirty = True
                continue
            if key.name == "NOTICE":
                continue
            if key.name == "CONTEXT":
                if self.view is app.screen:
                    controls.actions(self, app, self.view)
                    app.dirty = True
                continue
            if key.name.startswith("ACTION_"):
                callback = self.callbacks.get(key.name)
                if self.view is app.screen and callback:
                    callback()
                    app.dirty = True
                continue
            if key.name.startswith("TAP_"):
                binding = self.bindings.get(key.name)
                if self.view is not app.screen or not binding:
                    continue
                field, value, activate = binding
                if field == "choice" and value == 0:
                    yield Key("ESC")
                    continue
                setattr(self.view, field, value)
                app.dirty = True
                if activate:
                    yield Key(activate if isinstance(activate, str) else "ENTER")
                continue
            if not app.screen.text_mode and key.char.lower() in ("f", "x", "z", "c"):
                yield Key(key.name, "", key.repeat)
            else:
                yield key

    def notice(self, text):
        c = Canvas((self.size, self.size))
        c.rect((0, 0, self.size, HEADER - 1), fill=SURFACE)
        c.text((PAD, (HEADER - self.title.size) // 2 - 3), "Quartermaster Lite", self.title, GOLD)
        y = self.size // 2 - 40
        for line in c.wrap(text, self.size - 2 * PAD, self.body):
            c.text_center(self.size // 2, y, line, self.body, TEXT)
            y += self.body.size + 10
        return c.image
