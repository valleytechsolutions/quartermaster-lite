"""Compose the 720×720 Hackberry screen using Quartermaster state and its existing key actions."""

import time

from PIL import Image

from qmlite import alert_view, boot, compass, home_icons, controls, audio, keyboard, live
from quartermaster.logbook.tracker import WIFI
from quartermaster.ui import gfx, radio_screens, recon_screens, screens
from quartermaster.ui.screens import homewifi
from quartermaster.ui.gfx import (AMBER, BG, CYAN, FAINT, FOOTER_H, GOLD, GREEN, LINE,
                                  MUTED, RED, STATUS_H, SURFACE, SURFACE_2, TEXT, Canvas, clock, font, mix, rssi_color)
from quartermaster.ui.keys import Key
from quartermaster.ui.screens.base import TOP, plural
from quartermaster.ui.wifi_text import network_title
from quartermaster.ui.screens.dialogs import Confirm, Picker, TextInput
from quartermaster.ui.screens.settings import Settings
from quartermaster.ui.screens.wardrive import SECURITY_COLOR, gps_wait
from qmupdate import page as update_page
from qmupdate.page import Updates
from qmhistory import pages as history_pages
from qmhistory.screens import NATIVE as HISTORY
from qmreport import pages as report_pages
from qmreport.screens import NATIVE as REPORTS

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


CARD_ICONS = {"USB": "wifi", "INT": "wifi", "WIFI": "wifi", "SCAN": "wifi", "BT": "bluetooth", "GPS": "pin", "LORA": "mesh",
              "ADSB": "plane", "NODE": "node", "NEW": "node", "!": "alert", "DEEP": "eye"}


class LiteUI:
    # From top to bottom: counters and their height, channels, radios, devices, end.
    DRIVE = (76, 86, 172, 396, 456, 710)
    RECON = (76, 164, 500, 710)
    CHART_FACES = font("bold", 20), font("display", 21), font("ui", 15)

    def __init__(self, size=SIZE):
        self.size = size
        self.left, self.right = PAD, size - PAD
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
        self.spectrum = live.Spectrum()
        self.trends = {name: live.Trend() for name in ("wifi", "ble", "rows")}

    # --- what the screen holds ---------------------------------------------------------------------------------

    def native(self, screen, app):
        """Whether this screen has a layout of its own here."""
        if isinstance(screen, screens.Home):
            return True
        if isinstance(screen, (Settings, radio_screens.RadioMenu, homewifi.HomeWifi, screens.Hardware, Picker, audio.Speakers, keyboard.Controls,
                               Updates) + controls.NATIVE + REPORTS + HISTORY):
            return True
        if isinstance(screen, recon_screens.Recon):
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

    def spot(self, box, callback):
        """A map: callback(x, y) gets the pixel that was tapped."""
        name = "SPOT_%x_%d" % (id(self.view), len(self.callbacks))
        self.callbacks[name] = callback
        self.target(box, name)

    # --- chrome ------------------------------------------------------------------------------------------------

    def header(self, c, app, title, back=False):
        c.rect((0, 0, self.size, HEADER - 2), fill=SURFACE)
        c.line((0, HEADER - 1, self.size, HEADER - 1), fill=LINE)
        if back:
            live.card(c, (12, 9, 112, 54), radius=12)
            c.line((35, 22, 26, 31, 35, 40), fill=GOLD, width=3)
            c.put((47, 31), "Back", self.small, TEXT, "lm")
            self.target((0, 0, 121, 63), "ESC")
        else:
            c.paste(c.art("quartermaster-logo-dark.png", (48, 35)), (18, 13))
        live.card(c, (652, 9, 708, 54), radius=12)
        for x in (669, 680, 691):
            live.dot(c, x, 31, TEXT, 6)
        self.callback((650, 8, 710, 56), lambda: controls.actions(self, app, self.view))
        right = self.size - 82
        battery = app.hw.battery
        if battery:
            level = battery["percent"]
            color = GREEN if battery["charging"] else RED if level <= 10 else AMBER if level <= 20 else TEXT
            self._battery(c, right - 34, 23, level, color)
            reading = ("+" if battery["charging"] else "") + "%d%%" % level
            c.put((right - 42, 31), reading, self.monob, color, "rm")
            right -= 58 + int(c.text_width(reading, self.monob))
        words, color, busy = self.state_pill(app)
        wide = round(c.text_width(words, self.monob)) + 44
        live.card(c, (right - wide, 14, right, 49), color, busy, radius=17, weight=1)
        live.dot(c, right - wide + 18, 31, color, 9, busy)
        c.put((right - wide + 31, 32), words, self.monob, color, "lm")
        right -= wide + 12
        if back:
            c.text((128, 31), title, self.title, TEXT, width=right - 128, anchor="lm")
        else:
            wordmark = font("display", 27)
            c.text((78, 31), title, wordmark, TEXT, width=right - 78, anchor="lm")
            suffix = 90 + c.text_width(title, wordmark)
            if suffix + 58 < right:
                c.put((suffix, 33), "L I T E", font("monob", 14), GOLD, "lm")

    @staticmethod
    def state_pill(app):
        """What the app is doing now, in as few words as a narrow header holds: (words, color, live)."""
        fix = app.gps.snapshot()
        lost = "NO GPS" if fix.get("source", "none") == "none" else "GPS…"
        if app.wardriving and app.drive is not None:
            return (lost, AMBER, True) if app.drive.waiting else ("REC " + clock(app.drive.elapsed()), RED, True)
        if getattr(app, "recon_running", False):
            return "RECON", CYAN, True
        return ("GPS", GREEN, False) if fix.get("valid") else (lost, AMBER, False)

    def _battery(self, c, x, y, level, color):
        c.rect((x, y, x + 28, y + 16), outline=color, radius=4, width=2)
        c.rect((x + 30, y + 5, x + 32, y + 11), fill=color)
        fill = max(0, min(22, int(22 * level / 100)))
        if fill:
            c.rect((x + 3, y + 3, x + 3 + fill, y + 13), fill=color, radius=1)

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

    @staticmethod
    def clear_live(c, top, bottom):
        """A notice stays readable: whatever it covers stops moving under it."""
        parts = c.image.info.pop("live", ())
        kept = tuple(p for p in parts if p[2] >= bottom or p[2] + p[0].size[1] <= top)
        if kept:
            c.image.info["live"] = kept

    def message(self, c, app, banners):
        """The alert banner or the toast of the moment, at the foot of the body, as large as it needs."""
        message, color = self._message(app, banners)
        if not message:
            return
        view = None if app.toast_text and time.monotonic() < app.toast_until else alert_view.current(app, banners)
        if view is not None:
            driving = isinstance(app.screen, (screens.Wardrive, recon_screens.Recon))
            y = BODY_TOP + 14 if isinstance(app.screen, screens.Home) or (
                app.cfg.get("alert_place") == "top" and not driving) else self.size - 158
            for name in ("idle_dial", "idle_symbols"):
                c.image.info.pop(name, None)
            self.clear_live(c, y, y + 146)
            alert_view.paint(self, c, app, view, PAD, self.size - PAD, y)
            pulse = c.image.info.pop("alert_pulse")
            c.image.info["live"] = (*c.image.info.get("live", ()), (pulse, pulse.x, pulse.y))
            return
        lines = c.wrap(message, self.size - 2 * PAD - 28, self.body)[:3]
        h = len(lines) * (self.body.size + 8) + 20
        y = BODY_TOP + 14 if isinstance(app.screen, screens.Home) else self.size - h - 12
        self.clear_live(c, y, y + h)
        live.card(c, (PAD, y, self.size - PAD, y + h), color, True)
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
        c.put((64, top + 32), status, font("monob", 17), color, "lm")
        live.dot(c, 46, top + 32, color, 9, color != GOLD)
        c.text((36, top + 78), title, font("display", 42), TEXT, width=420, anchor="lm")
        c.text((38, top + 121), detail + "  ·  " + hardware, font("ui", 20), MUTED, width=410, anchor="lm")
        self.reach(c, app, 38, top + 152)

    def reach(self, c, app, x, y):
        """The bands these radios can hear, and Bluetooth, each in its color."""
        bands = {band for adapter in app.hw.adapters for band in adapter.get("bands", ())}
        face = font("monob", 15)
        for band in live.BANDS:
            live.tag(c, (x, y, x + 84, y + 28), band + " GHz", live.band_color(band) if band in bands else FAINT, face)
            x += 92
        live.tag(c, (x, y, x + 108, y + 28), "Bluetooth", live.BT if app.hw.bluetooth else FAINT, face)

    def live_card(self, c, app, top, ready):
        """Home during a drive: the clock, the counters and the channels at work. Never queries a radio."""
        drive = app.drive
        totals, bands = drive.tracker.summary(), drive.status()["bands"]
        live.card(c, (20, top, 699, top + 199), GREEN if ready else AMBER, radius=18)
        live.dot(c, 46, top + 28, RED, 9, True)
        c.put((64, top + 28), "CURRENT WARDRIVE", self.monob, TEXT, "lm")
        c.text((38, top + 72), clock(drive.elapsed()), font("display", 42), TEXT, width=290, anchor="lm")
        for i, (label, number, ink) in enumerate((("Wi-Fi", totals["wifi"], GOLD), ("Bluetooth", totals["ble"], live.BT),
                                                 ("Logged", drive.rows, GREEN))):
            x = 40 + i * 98
            c.text((x, top + 120), format(number, ","), font("display", 25), ink, width=92, anchor="lm")
            c.put((x, top + 146), label, self.tiny, MUTED, "lm")
        c.put((40, top + 177), "GPS fix" if ready else "GPS fix lost", self.tiny, GREEN if ready else AMBER, "lm")
        c.put((160, top + 177), "View session  ›", self.tiny, TEXT, "lm")
        self.spectrum.place(c, (346, top + 36, 682, top + 162), self.survey_of(app))
        for band, (a, b, _) in self.spectrum.lanes.items():
            c.put((346 + a, top + 24), band + (" GHz" if b - a > 70 else ""), font("monob", 15), live.band_color(band), "lm")
            c.put((346 + a, top + 179), "{:,}".format(bands.get(band, 0)), self.monob, TEXT, "lm")
        self.target((20, top, 699, top + 199), "W")

    @staticmethod
    def survey_of(app):
        """The channels at work, from the scanner itself or, for the older one, from what was heard lately."""
        survey = app.survey() if hasattr(app, "survey") else None
        if survey is None and app.wardriving:
            survey = live.from_devices(app.drive.tracker.recent(300, (WIFI,)), app.drive.clock())
        return survey

    def drive_page(self, c, app, screen, state, limit=None):
        if state is None:
            self.heading(c, "Wardrive", "No wardrive is running.")
            return
        screen.notices(app, state)
        waiting = state["waiting_for_fix"]
        now = app.drive.clock()
        survey = self.survey_of(app)
        y, tall, chart, chips_y, feed, bottom = self.DRIVE
        wide = (self.right - self.left - 24) // 3
        if waiting:
            self.gps_card(c, app, state, (self.left, y, self.right, y + tall))
        else:
            for i, (key, label, value, color) in enumerate((("wifi", "WI-FI", state["wifi"], GOLD),
                                                           ("ble", "BLUETOOTH", state["ble"], live.BT),
                                                           ("rows", "LOGGED ROWS", state["rows"], GREEN))):
                trend = self.trends[key]
                trend.add(id(app.drive), value)
                self.counter(c, (self.left + i * (wide + 12), y, self.left + i * (wide + 12) + wide, y + tall), label, value, color, trend)
        live.spectrum_card(self, c, (self.left, chart, self.right, chips_y - 10), app, survey, state["bands"],
                           self.CHART_FACES)
        # Each radio, and what it listens to at this moment.
        chips = live.radio_chips(app, state, survey)
        shown = chips if len(chips) <= 4 else chips[:3] + chips[-1:]
        wide = (self.right - self.left - 10 * (len(shown) - 1)) // max(1, len(shown))
        for i, (name, words, color, busy) in enumerate(shown):
            x = self.left + i * (wide + 10)
            live.card(c, (x, chips_y, x + wide, chips_y + 50), color if busy else None, radius=12)
            live.dot(c, x + 20, chips_y + 25, color, 8, busy)
            c.text((x + 36, chips_y + 14), name, font("bold", 16), TEXT, width=wide - 44, anchor="lm")
            c.text((x + 36, chips_y + 35), words, font("ui", 15), color, width=wide - 44, anchor="lm")
        warning = screen.warning(app, state)
        bottom = (bottom if limit is None else limit)
        live.card(c, (self.left, feed, self.right, bottom))
        if warning:
            c.line((self.left + 1, bottom - 32, self.right - 1, bottom - 32), fill=LINE)
            live.icon(c, "alert", self.left + 14, bottom - 26, 20, warning[1])
            c.text((self.left + 42, bottom - 16), warning[0], self.tiny, warning[1], width=self.right - self.left - 56, anchor="lm")
            bottom -= 32
        self.extras(c, app, state, self.left + 18, feed + 25, self.right - 380)
        x = self.right - 12 - 3 * 116
        for value, label in screen.LABEL.items():
            def choose(value=value):
                screen.filter = value
                app.change("live_list", value)
            picked = screen.filter == value
            if picked:
                live.card(c, (x, feed + 7, x + 110, feed + 43), GOLD, True, radius=10, weight=1)
            c.put((x + 55, feed + 25), label, self.tiny, GOLD if picked else MUTED, "mm")
            self.callback((x, feed + 2, x + 114, feed + 48), choose)
            x += 116
        row = 34
        devices = app.drive.tracker.recent(max(0, (bottom - feed - 50) // row), screen.KINDS[screen.filter])
        for index, device in enumerate(devices):
            self.device_row(c, feed + 50 + index * row, device, now)
        if not devices:
            live.dot(c, self.left + 30, feed + 82, GOLD, 9, True)
            c.text((self.left + 50, feed + 82), "Radios are warming up. The counters and the log start at the GPS fix." if waiting else
                   "Listening for the first device…", self.tiny, MUTED, anchor="lm", width=self.right - self.left - 70)

    def recon_page(self, c, app, screen):
        """Recon's own list, with the channels it is working through underneath."""
        recon, said = app.recon, recon_screens
        top, list_y, chart, bottom = self.RECON
        span = self.right - self.left
        recon.unseen_alerts = 0
        if not app.recon_running:
            screen.chosen, screen.devices, screen.listed = None, [], False
            self.heading(c, "Recon", "Looks for cameras, trackers and other devices that watch people.")
            live.card(c, (self.left, 170, self.right, 548))
            for index, (label, value, color) in enumerate(screen.ready_rows(app)):
                y = 202 + index * 62
                if index:
                    c.line((self.left + 20, y - 31, self.right - 20, y - 31), fill=LINE)
                c.put((self.left + 24, y), label, self.small, MUTED, "lm")
                c.text((self.left + 190, y), value, self.small, color, width=span - 226, anchor="lm")
            box = (self.left, 566, self.right, 650)
            live.card(c, box, GOLD, True, radius=18)
            face = font("display", 30)
            left = (self.left + self.right - c.text_width("Start Recon", face) - 48) / 2
            live.icon(c, "eye", left, 591, 34, GOLD)
            c.put((left + 48, 608), "Start Recon", face, GOLD, "lm")
            self.target(box, "SPACE")
            return
        summary = recon.summary()
        for index, (label, key, color) in enumerate((("FLAGGED", "flagged", AMBER), ("STRONG", "strong", RED),
                                                    ("WI-FI", "wifi", GOLD), ("BLUETOOTH", "ble", live.BT))):
            wide = (span - 30) // 4
            x = self.left + index * (wide + 10)
            value = summary[key]
            live.card(c, (x, top, x + wide, top + 78), color if value else None)
            c.put((x + 16, top + 20), label, font("monob", 14), MUTED, "lm")
            c.text((x + 15, top + 53), f"{value:,}", font("display", 34), color if value else TEXT, width=wide - 26, anchor="lm")
        survey = self.survey_of(app)
        if survey is not None:
            counts = {band: info.get("found", 0) for band, info in survey.get("bands", {}).items()}
            live.spectrum_card(self, c, (self.left, chart, self.right, bottom), app, survey, counts,
                               self.CHART_FACES)
            bottom = chart - 10
        live.card(c, (self.left, list_y, self.right, bottom))
        words = ("All devices" if screen.show_all else "Flagged only") + "  ·  " + ("threat", "signal", "recent")[screen.sort]
        c.put((self.left + 18, list_y + 22), words.upper(), font("monob", 15), MUTED, "lm")
        c.put((self.right - 18, list_y + 22), clock(recon.elapsed()), font("monob", 15), MUTED, "rm")
        errors = sorted(set(recon.errors.values()))
        y = list_y + 42
        if errors:
            c.text((self.left + 18, y + 12), said.recon_error(errors[0]), self.tiny, AMBER, width=span - 36, anchor="lm")
            y += 28
        devices = screen.devices = recon.device_list(screen.show_all, screen.SORTS[screen.sort])
        screen.listed = bool(devices)
        if not devices:
            middle = (y + bottom) // 2
            c.text(((self.left + self.right) / 2, middle - 18), "No devices heard yet" if screen.show_all else "Nothing flagged nearby",
                   self.title, TEXT, anchor="mm")
            c.text(((self.left + self.right) / 2, middle + 18), "Flagged devices appear here. Press A to list everything heard.",
                   self.tiny, MUTED, anchor="mm")
            return
        row = 42
        visible = screen.VISIBLE = max(1, (bottom - 8 - y) // row)
        screen.keep(devices, visible)
        now, chip = recon.clock(), font("monob", 14)
        for offset, device in enumerate(devices[screen.top:screen.top + visible]):
            index, at = screen.top + offset, y + offset * row
            stale = now - device["last_seen"] > 60
            box = (self.left + 8, at, self.right - 36, at + row - 4)
            if index == screen.index:
                live.card(c, box, GOLD, False, radius=9)
                c.rect((self.left + 8, at + 9, self.left + 11, at + row - 13), fill=GOLD, radius=1)
            wifi = device["transport"] == "wifi"
            live.icon(c, "wifi" if wifi else "bluetooth", self.left + 22, at + 9, 20, GOLD if wifi else live.BT)
            kind = device.get("category")
            if kind:
                live.tag(c, (self.left + 54, at + 7, self.left + 154, at + 31), c.fit(said.category_short(kind), 92, chip),
                         said.CATEGORY_COLOR.get(kind, MUTED), chip)
            title = said.device_title(device)
            c.text((self.left + 168, at + 19), "Following  " + title if device.get("follow") else title, self.small,
                   RED if device.get("follow") else MUTED if stale else TEXT, width=span - 456, anchor="lm")
            if kind:
                for i in range(3):
                    c.rect((self.right - 272 + i * 15, at + 13, self.right - 262 + i * 15, at + 25), radius=2,
                           fill=said.GRADE_COLOR.get(device.get("confidence", 0), FAINT) if i < device.get("confidence", 0) else LINE)
            ink = MUTED if stale else rssi_color(device.get("rssi"))
            if device.get("rssi") is not None:
                live.bars(c, self.right - 208, at + 29, None if stale else device["rssi"], ink)
                c.put((self.right - 116, at + 19), str(device["rssi"]), self.monob, ink, "rm")
            c.put((self.right - 52, at + 19), gfx.ago(now - device["last_seen"]), font("mono", 15), MUTED, "rm")
            self.row_target(box, index)
        self.scrollbar(c, screen, len(devices), visible, y, y + visible * row - 4)

    def counter(self, c, box, label, value, color, trend):
        x0, y0, x1, y1 = box
        live.card(c, box, color)
        c.put((x0 + 18, y0 + 24), label, font("monob", 15), MUTED, "lm")
        rate = trend.per_minute()
        if rate:
            c.put((x1 - 16, y0 + 24), f"+{rate:,}/min", font("monob", 15), color, "rm")
        text = f"{value:,}"
        face = next((font("display", size) for size in ((44, 37, 31) if y1 - y0 > 90 else (37, 31, 27)) if c.text_width(text, font("display", size)) <= 160),
                    font("display", 26))
        c.put((x0 + 17, (y0 + y1) // 2 + 15), text, face, color, "lm")
        live.spark(c, (max(x0 + 118, x0 + 30 + round(c.text_width(text, face))), y0 + 38, x1 - 12, y1 - 10), trend.smooth(), color)

    def gps_card(self, c, app, state, box):
        x0, y0, x1, y1 = box
        detail, hint = gps_wait(app, state)
        live.card(c, box, AMBER, True, radius=16, weight=1)
        live.icon(c, "pin", x0 + 26, (y0 + y1) // 2 - 21, 42, AMBER)
        middle = (y0 + y1) // 2
        c.text((x0 + 92, middle - 25), "RECORDING WAITS FOR GPS", self.monob, AMBER, width=x1 - x0 - 110, anchor="lm")
        c.text((x0 + 92, middle + 2), detail, self.small, TEXT, width=x1 - x0 - 110, anchor="lm")
        c.text((x0 + 92, middle + 27), hint, self.tiny, MUTED, width=x1 - x0 - 110, anchor="lm")

    def device_row(self, c, y, device, now):
        """One device heard just now. A new one stands out for a moment."""
        wifi = device.kind == WIFI
        color = live.band_color(device.band) if wifi else live.BT
        if 0 <= now - device.first_seen < 3:
            c.rect((self.left + 6, y + 1, self.right - 6, y + 34), fill=mix(c.hue(color), c.hue(SURFACE), .12), radius=8)
        live.tag(c, (self.left + 16, y + 6, self.left + 62, y + 29), (device.band or "?") if wifi else "BT", color, font("monob", 14))
        name = network_title(device.name, getattr(device, "previous_name", ""), device.mac) if wifi else device.name or device.mac
        c.text((self.left + 78, y + 18), name, self.small, MUTED if device.ignored or not device.name else TEXT, width=self.right - self.left - 384, anchor="lm")
        if device.ignored:
            c.put((self.right - 296, y + 18), "IGNORED", font("monob", 14), FAINT, "lm")
        elif wifi:
            c.text((self.right - 296, y + 18), device.security, font("monob", 14), SECURITY_COLOR.get(device.security, MUTED),
                   width=90, anchor="lm")
            c.put((self.right - 128, y + 18), "ch " + str(device.channel or "?"), font("mono", 15), MUTED, "rm")
        if device.rssi is not None:
            ink = rssi_color(device.rssi)
            c.put((self.right - 60, y + 18), str(device.rssi), self.monob, ink, "rm")
            live.bars(c, self.right - 46, y + 28, device.rssi, ink)

    def heading(self, c, title, detail=""):
        c.text((self.left + 4, 78), title, font("display", 29), TEXT, width=self.right - self.left - 8)
        if detail:
            c.text((self.left + 5, 120), detail, self.tiny, MUTED, width=self.right - self.left - 8)

    def extras(self, c, app, state, x, y, right):
        """What else this drive keeps count of, in front of the filters."""
        quiet, watch, face = recon_screens.quiet_text(app.drive.watch), state.get("watch"), font("monob", 15)
        fields = [("Quiet " + quiet, MUTED)] if quiet else \
            [(plural(watch["alerts"], "alert"), RED if watch["urgent"] else AMBER)] if watch and watch["alerts"] else []
        fields += [("{:,} {}".format(state[name], name), color) for name, color in (("mesh", CYAN), ("aircraft", TEXT))
                   if state.get(name) is not None]
        for words, color in fields or [("HEARD JUST NOW", MUTED)]:
            wide = round(c.text_width(words, face))
            if x + wide > right:
                break
            c.put((x, y), words, face, color, "lm")
            x += wide + 18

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
        if self.native(screen, app) and not isinstance(screen, screens.Home):
            live.backdrop(c)
        under = next(s for s in reversed(app.stack) if not isinstance(s, screens.Modal))
        modal = screen is not under
        title = screen.title if isinstance(screen, (Picker,) + controls.NATIVE) else getattr(under, "short_title", "") or under.title or "Quartermaster"
        if title == "MESH LOGS":
            title = "LoRa Logs"
        self.header(c, app, "Quartermaster" if isinstance(screen, screens.Home) else title.title()
                    if title.isupper() else title, back=modal or not isinstance(screen, screens.Home))
        if self.native(screen, app) and (not modal or isinstance(screen, (Picker,) + controls.NATIVE)):
            if isinstance(screen, screens.Home):
                if getattr(app, "package", None):
                    self.home(c, app, screen, self.size - 42)
                    c.put((24, 693), "Tap to open  ·  Arrow keys + Enter", self.tiny, MUTED, "lm")
                    update_page.button(self, c, app, (430, 674, 700, 712), self.tiny)
                else:
                    self.home(c, app, screen, self.size)
            elif isinstance(screen, Picker):
                self.picker(c, screen)
            elif isinstance(screen, Settings):
                self.settings(c, app, screen)
            elif isinstance(screen, radio_screens.RadioMenu):
                self.radios(c, app, screen)
            elif isinstance(screen, homewifi.HomeWifi):
                self.networks(c, app, screen)
            elif isinstance(screen, recon_screens.Recon):
                self.recon_page(c, app, screen)
            elif isinstance(screen, screens.Hardware):
                self.hardware(c, app, screen)
            elif isinstance(screen, controls.NATIVE):
                controls.render(self, c, app, screen)
            elif isinstance(screen, audio.Speakers):
                audio.render(self, c, app, screen)
            elif isinstance(screen, keyboard.Controls):
                keyboard.render(self, c)
            elif isinstance(screen, Updates):
                update_page.paint(self, c, app, screen, (22, 86, 698, 690))
            elif isinstance(screen, HISTORY):
                history_pages.paint(self, c, app, screen, (16, 76, 704, 708))
            elif isinstance(screen, REPORTS):
                report_pages.paint(self, c, app, screen, (16, 76, 704, 708))
            else:
                self.drive_page(c, app, screen, app.drive.status())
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

    @staticmethod
    def row_card(c, box, selected, radius=10):
        live.card(c, box, GOLD if selected else None, selected, radius=radius, weight=1)
        if selected:
            middle = (box[1] + box[3]) // 2
            c.rect((box[0], middle - 12, box[0] + 3, middle + 12), fill=GOLD, radius=2)

    def picker(self, c, screen):
        screen.VISIBLE = 10
        screen.clamp(len(screen.options), screen.VISIBLE)
        for row, (_, label, detail) in enumerate(screen.options[screen.top:screen.top + screen.VISIBLE]):
            y = 120 + row * 50
            selected = screen.index == screen.top + row
            self.row_card(c, (18, y, self.size - 42, y + 44), selected)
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
        c.rect((self.size - 21, top, self.size - 17, bottom), fill=LINE, radius=2)
        c.rect((self.size - 24, round(y), self.size - 14, round(y + height)), fill=GOLD, radius=5)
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
                face = font("monob", 16)
                c.put((24, y + 30), label, face, GOLD, "lm")
                c.line((36 + round(c.text_width(label, face)), y + 30, self.size - 46, y + 30), fill=LINE)
                continue
            self.row_card(c, (16, y, self.size - 42, y + row - 6), selected)
            c.text((29, y + 12), label, self.small, TEXT, width=380)
            c.text((self.size - 62, y + 12), screen.value(app, name), self.small, GOLD, width=210, anchor="ra")
            self.row_target((16, y, self.size - 42, y + row - 6), screen.top + offset)
        self.scrollbar(c, screen, len(screen.items), screen.VISIBLE, top, top + row * screen.VISIBLE)
        key, _, _, help_line = screen.items[screen.index]
        locked = screen.locked(app, key)
        detail = "Stop %s to change this setting." % locked if locked else screen.helper_words(app, key) or help_line
        for i, line in enumerate(c.wrap(detail, self.size - 52, self.small)[:3]):
            c.text((24, 568 + i * 23), line, self.small, AMBER if locked else MUTED)
        if getattr(app, "package", None):
            update_page.button(self, c, app, (16, 652, self.size - 42, 704), self.small)

    def radios(self, c, app, screen):
        shown = radio_screens.entries(app)
        visible = 4
        screen.clamp(len(shown), visible)
        descriptions = {"aircraft": "ADS-B aircraft · RTL-SDR or selected HackRF receiver",
                        "lora": "Meshtastic & MeshCore · USB LoRa stick or LoRaPipe",
                        "listen": "Receive audio · compatible RTL-SDR USB receiver",
                        "stick": "Receiver details, availability and health check"}
        for offset, (key, label, icon, detail) in enumerate(shown[screen.top:screen.top + visible]):
            i = screen.top + offset
            y = 84 + offset * 128
            selected = i == screen.index
            self.row_card(c, (18, y, self.size - 42, y + 112), selected, 14)
            live.icon(c, icon, 35, y + 25, 38, GOLD if selected else TEXT)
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
            self.row_card(c, (16, y, self.size - 42, y + 57), selected)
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
        cards = app.scan_cards(screen.cards(app)) if hasattr(app, "scan_cards") else screen.cards(app)
        for card in cards:
            if card.get("tag") == "LORA" and not getattr(app.cap, "cardputer", True):
                card["title"] = "%s for mesh nodes" % app.cap.label
                if not app.cap.found and "cap" in card.get("detail", "").lower():
                    card["detail"] = "Connect a supported USB LoRa radio."
        screen.VISIBLE = visible = 5
        screen.top = max(0, min(screen.top, len(cards) - visible))
        for offset, item in enumerate(cards[screen.top:screen.top + visible]):
            self.radio_card(c, item, (16, 78 + offset * 126, self.size - 42, 194 + offset * 126), self.small)
        self.scrollbar(c, screen, len(cards), visible, 78, 78 + visible * 126 - 10)

    @staticmethod
    def radio_card(c, item, box, face):
        """One receiver: its kind, its name, what it does, and its bands in their colors."""
        x0, y0, x1, y1 = box
        middle = (y0 + y1) // 2
        kind, color = item.get("tag", ""), item.get("color", GOLD)
        if kind == "BT" and color == CYAN:
            color = live.BT
        live.card(c, box, AMBER if item.get("edge") == AMBER else None)
        live.card(c, (x0 + 14, middle - 34, x0 + 82, middle + 34), color, radius=16)
        live.icon(c, CARD_ICONS.get(kind, "chip"), x0 + 32, middle - 16, 32, color)
        title, detail = item.get("title", ""), item.get("detail", "")
        name, _, rest = title.partition("  ") if kind in ("USB", "INT", "BT") else (title, "", "")
        c.text((x0 + 100, y0 + 28), rest.strip() or name, font("bold", 24), TEXT, width=x1 - x0 - 118, anchor="lm")
        x = x1 - 18
        bands = item.get("bands", ())
        for band in reversed(bands):
            live.tag(c, (x - 48, y1 - 46, x, y1 - 20), band, live.band_color(band), font("monob", 15))
            x -= 55
        right = str(item.get("right", "") or "")
        if bands and right.replace("/", "").replace(" ", "").replace(".", "").replace("GHz", "").isdigit():
            right = ""
        words = "  ·  ".join(w for w in (name if rest else "", detail, right) if w)
        if kind in ("USB", "INT"):
            words = ("USB" if kind == "USB" else "Built in") + "  ·  " + words
        lines = c.wrap(words, x - x0 - 112, face)
        pitch = face.size + 5
        if len(lines) > 2 or y1 - y0 < 110:
            lines = [c.fit(words, x - x0 - 112, face)] if y1 - y0 < 110 else [lines[0], c.fit(" ".join(lines[1:]), x - x0 - 112, face)]
        first = y0 + 52 + (y1 - y0 - 62 - pitch * len(lines)) / 2 + pitch / 2
        for i, line in enumerate(lines):
            c.put((x0 + 100, first + i * pitch), line, face, item.get("detail_color", MUTED), "lm")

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
            if key.name.startswith("SPOT_"):
                callback = self.callbacks.get(key.name)
                if self.view is app.screen and callback and "," in key.char:
                    callback(*map(int, key.char.split(",")))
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
