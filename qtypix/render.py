"""TypixDeck's 4:3 interface. Collection state is read, never changed by drawing."""

from PIL import Image
from qmlite import compass, controls, home_icons, live
from qmlite.render import LiteUI
from quartermaster.ui import gfx, radio_screens, recon_screens, screens
from quartermaster.ui.gfx import (Canvas, font, BG, SURFACE, GOLD, TEXT, MUTED, LINE,
                                 GREEN, AMBER, RED, CYAN, clock, mix)
from quartermaster.ui.screens.base import Screen
from quartermaster.ui.screens.dialogs import Picker
from quartermaster.ui.screens.settings import Settings
from quartermaster.ui.screens.radio_assignments import RadioAssignments, assignment_words
from quartermaster.ui.screens.homewifi import HomeWifi
from quartermaster.ui.screens.sounds import MySounds
from qtypix.settings import ShortcutSettings, DeviceHealth
from qtypix.shortcuts import KEYS, SYMBOLS
from qmupdate import page as update_page
from qmupdate.page import Updates
from qmlite import alert_view
from qmhistory import pages as history_pages
from qmhistory.screens import NATIVE as HISTORY
from qmreport import pages as report_pages
from qmreport.screens import NATIVE as REPORTS

WIDTH, HEIGHT = 1024, 768
LEFT, RIGHT, TOP, BOTTOM = 218, 1004, 94, 740
PANE = (LEFT, TOP, RIGHT, BOTTOM)
NAV = (("Home", "home"), ("Wardrive", "wifi"), ("Recon", "eye"), ("Radio", "tower"), ("Hardware", "chip"),
       ("Logs", "folder"), ("Stats", "podium"), ("Node", "node"), ("Settings", "sliders"))


class Standby(Screen):
    title = "WARDRIVE"

    def hints(self, app):
        return [("OK", "Start wardrive"), ("Esc", "Back")]

    def handle(self, key, app):
        if key == "ENTER" or key == "SPACE":
            app.start_wardrive()
            return True
        return super().handle(key, app)


class TypixUI(LiteUI):
    DRIVE = (TOP - 4, 98, 200, 462, 522, BOTTOM + 8)
    RECON = (90, 178, 534, BOTTOM + 8)
    CHART_FACES = font("bold", 24), font("display", 24), font("ui", 15)

    def __init__(self):
        super().__init__(WIDTH)
        self.title, self.body = font("bold", 27), font("ui", 24)
        self.small, self.tiny = font("ui", 21), font("ui", 17)
        self.left, self.right = LEFT, RIGHT

    def native(self, screen, app):
        return isinstance(screen, (screens.Home, screens.Wardrive, recon_screens.Recon, Standby, Settings, Picker,
                                   screens.Hardware, radio_screens.RadioMenu, RadioAssignments, HomeWifi, MySounds,
                                   ShortcutSettings, DeviceHealth, Updates)
                          + controls.NATIVE + REPORTS + HISTORY) and not getattr(screen, "lora_only", False)

    def button(self, c, box, label, action, selected=False, icon=None):
        live.card(c, box, GOLD if selected else None, selected, radius=12)
        x0, y0, x1, y1 = box
        ink = GOLD if selected else TEXT
        width = x1 - x0 - 22
        if icon:
            words = c.fit(label, width - 34, self.small)
            whole = c.text_width(words, self.small) + 34
            left = (x0 + x1 - whole) / 2
            live.icon(c, icon, left, (y0 + y1) / 2 - 12, 24, ink)
            c.put((left + 34, (y0 + y1) / 2), words, self.small, ink, "lm")
        else:
            c.text(((x0 + x1) / 2, (y0 + y1) / 2), label, self.small, ink, width=width, anchor="mm")
        self.callback(box, action)

    @staticmethod
    def section(app):
        from quartermaster.ui.node_screen import NodeMenu
        from quartermaster.ui.stats_screen import StatsPages
        from quartermaster.ui.recon_screens import Recon
        routes = (
            ((Standby, screens.Wardrive, screens.Summary), "Wardrive"),
            ((Settings, ShortcutSettings, DeviceHealth, RadioAssignments, HomeWifi, MySounds), "Settings"),
            ((screens.Hardware,), "Hardware"),
            ((screens.Logs, screens.LogDetail, screens.LogReport), "Logs"),
            ((NodeMenu, screens.Nodes, screens.NodeDetail, screens.Pairing), "Node"),
            ((radio_screens.RadioMenu,), "Radio"),
            ((StatsPages,), "Stats"),
            ((Recon,), "Recon"),
        )
        # Keep the originating section while a detail page or picker is open.
        # Screen titles are translated and need not match a navigation label.
        for page in app.stack[1:]:
            for classes, name in routes:
                if isinstance(page, classes):
                    return name
        return "Home" if isinstance(app.screen, screens.Home) else None

    def state_words(self, app, drive_state):
        """What the app is doing now, as (words, color, whether it is live)."""
        fix = app.gps.snapshot()
        if app.wardriving:
            if drive_state.get("error"):
                return "RECORDING ERROR", RED, False
            if drive_state["waiting_for_fix"]:
                return "WAITING FOR GPS", AMBER, True
            if not drive_state.get("gps_usable", fix.get("valid")):
                return ("LOCAL RECORDING" if drive_state.get("log_without_fix", "off") != "off" else "GPS PAUSED"), AMBER, True
            return "REC  " + clock(app.drive.elapsed()), RED, True
        if app.recon_running:
            return "RECON ACTIVE", CYAN, True
        return ("GPS FIX", GREEN, False) if fix.get("valid") else ("GPS SEARCHING", AMBER, False)

    def chrome(self, c, app, modal, drive_state=None):
        # A projected page brings its own flat ground.
        if self.native(app.screen, app) and not isinstance(app.screen, (HomeWifi,) + controls.NATIVE):
            live.backdrop(c)
        c.rect((0, 0, WIDTH, 75), fill=SURFACE)
        c.line((0, 76, WIDTH, 76), fill=LINE)
        c.paste(c.art("quartermaster-logo-dark.png", (52, 40)), (20, 18))
        c.put((84, 29), "QUARTERMASTER", font("display", 28), TEXT, "lm")
        c.put((85, 55), "T Y P I X D E C K", font("monob", 12), GOLD, "lm")
        words, color, busy = self.state_words(app, drive_state)
        wide = round(c.text_width(words, self.monob)) + 52
        right = 700
        live.card(c, (right - wide, 20, right, 56), color, busy, radius=18, weight=1)
        live.dot(c, right - wide + 21, 38, color, 9, busy)
        c.put((right - wide + 36, 38), words, self.monob, color, "lm")
        reading = app.hw.battery
        if reading:
            level = reading["percent"]
            ink = GREEN if reading["charging"] else RED if level <= 10 else AMBER if level <= 20 else TEXT
            c.rect((720, 30, 748, 46), outline=ink, radius=4, width=2)
            c.rect((750, 35, 752, 41), fill=ink)
            c.rect((723, 33, 723 + max(1, round(22 * level / 100)), 43), fill=ink, radius=1)
            c.put((760, 38), ("+" if reading["charging"] else "") + str(level) + "%", self.monob, ink, "lm")
        if not isinstance(app.screen, screens.Home):
            self.button(c, (822, 14, 908, 62), "Back", lambda: controls.send(app.screen, app, "ESC"))
        self.button(c, (918, 14, 1004, 62), "More", lambda: controls.actions(self, app, app.screen))
        if isinstance(app.screen, screens.Home):
            return
        c.rect((0, 77, 199, HEIGHT), fill=mix(c.hue(SURFACE), c.hue(BG), .55))
        c.line((200, 77, 200, HEIGHT), fill=LINE)
        section = self.section(app)
        for index, (name, icon) in enumerate(NAV):
            y = 90 + index * 62
            active, label = name == section, "Nodes" if name == "Node" else name
            busy = (name == "Wardrive" and app.wardriving) or (name == "Recon" and app.recon_running)
            ink = MUTED if modal else GOLD if active else TEXT
            if active and not modal:
                live.card(c, (10, y, 190, y + 53), GOLD, True, radius=12, weight=1)
                c.rect((10, y + 13, 14, y + 40), fill=GOLD, radius=2)
            live.icon(c, icon, 26, y + 15, 24, MUTED if modal else GOLD if active else MUTED)
            c.put((64, y + 27), label, self.small, ink, "lm")
            if busy:
                live.dot(c, 174, y + 27, RED if name == "Wardrive" else CYAN, 8, True)
            if not modal:
                self.callback((10, y, 190, y + 53), lambda name=name: app.navigate(name))
        c.line((24, 656, 176, 656), fill=LINE)
        if modal:
            return
        update_page.button(self, c, app, (10, 668, 190, 718), self.small, short=True, version=False)
        c.put((100, 741), "Installed: " + app.release, self.tiny, MUTED, "mm")

    def render(self, app, picture, banners):
        self.targets, self.bindings, self.callbacks, self.scroll = [], {}, {}, None
        self.core_info = None
        screen = self.view = app.screen
        c = Canvas((WIDTH, HEIGHT))
        modal = isinstance(screen, screens.Modal)
        drive_state = app.drive.status() if app.drive is not None and \
            (app.wardriving or isinstance(screen, screens.Wardrive)) else None
        self.chrome(c, app, modal, drive_state)
        if isinstance(screen, screens.Home):
            self.home_page(c, app, screen, drive_state)
        elif isinstance(screen, Standby):
            self.standby(c, app)
        elif isinstance(screen, screens.Wardrive) and not screen.lora_only:
            self.drive_page(c, app, screen, drive_state)
        elif isinstance(screen, recon_screens.Recon):
            self.recon_page(c, app, screen)
        elif isinstance(screen, Settings):
            self.settings_page(c, app, screen)
        elif isinstance(screen, Picker):
            self.list_page(c, screen, [(label, detail) for _, label, detail in screen.options], screen.title)
        elif isinstance(screen, ShortcutSettings):
            self.shortcuts_page(c, app, screen)
        elif isinstance(screen, DeviceHealth):
            self.health_page(c, app, screen)
        elif isinstance(screen, Updates):
            self.heading(c, "Updates", "Quartermaster Typix from GitHub. Nothing is installed until you say so.")
            update_page.paint(self, c, app, screen, (LEFT, 172, RIGHT, 728))
        elif isinstance(screen, HISTORY):
            history_pages.paint(self, c, app, screen, PANE)
        elif isinstance(screen, REPORTS):
            report_pages.paint(self, c, app, screen, PANE)
        elif isinstance(screen, screens.Hardware):
            self.hardware_page(c, app, screen)
        elif isinstance(screen, radio_screens.RadioMenu):
            self.radio_page(c, app, screen)
        elif isinstance(screen, RadioAssignments):
            from quartermaster.system import radio_choices
            rows = [(screen.title_of(radio), assignment_words(radio_choices.label(radio_choices.choice(app.cfg, radio))))
                    for radio in screen.radios(app)]
            self.list_page(c, screen, rows, "Radio assignments", visible=8)
        elif isinstance(screen, MySounds):
            from quartermaster.alerts import tones
            sounds = screen.sounds()
            self.list_page(c, screen, [(tones.name(tone), "Play") for tone in sounds], "My alert sounds", visible=8)
            if not sounds:
                c.text((LEFT + 16, 217), "Import your own WAV or MP3 alert sounds.", self.small, MUTED)
            self.button(c, (LEFT + 10, 663, RIGHT - 40, 724), "Add from phone",
                        lambda: controls.send(screen, app, "A"))
        elif isinstance(screen, HomeWifi):
            temporary = LiteUI()
            temporary.view = screen
            panel = Canvas((720, 720))
            temporary.networks(panel, app, screen)
            self.project(c, panel.image, temporary, (0, 64, 720, 648))
        elif isinstance(screen, controls.NATIVE):
            # Proven form editors share their model; remap pixels and hitboxes together.
            self.form_page(c, app, screen)
        else:
            self.core_page(c, app, picture)
        if self.native(screen, app):
            self.notice_banner(c, app, banners)
        regions = tuple(tuple(box) for box, _ in self.targets)
        blocker = c.image.info.pop("feedback_blocker", None)
        if blocker:
            # A hover outline must never paint over a notice that covers part of
            # its underlying tile. The notice itself remains a direct target.
            regions = tuple(box for box in regions if box == blocker or
                            box[2] < blocker[0] or box[0] > blocker[2] or
                            box[3] < blocker[1] or box[1] > blocker[3])
        selected = self.focus.selected(self)
        if selected and tuple(selected[0]) in regions:
            x, y, right, bottom = selected[0]
            c.rect((max(1, x - 2), max(1, y - 2), min(WIDTH - 2, right + 2), min(HEIGHT - 2, bottom + 2)),
                   outline=TEXT, radius=10, width=2)
        c.image.info["control_regions"] = regions
        c.image.info["control_view"] = id(screen)
        return c.image

    def heading(self, c, title, detail=""):
        c.text((LEFT + 6, TOP + 2), title, font("display", 29), TEXT, width=RIGHT - LEFT - 20)
        if detail:
            c.text((LEFT + 7, TOP + 42), detail, self.tiny, MUTED, width=RIGHT - LEFT - 20)

    def home_page(self, c, app, screen, drive_state):
        ready = app.gps.snapshot().get("valid")
        if app.wardriving:
            self.home_live(c, app, drive_state, ready)
        else:
            c.rect((20, 94, 1004, 310), fill=mix(BG, SURFACE, .44), outline=LINE, radius=18)
            # Reuse Lite's original chart, compass and logo without stretching them.
            c.paste(compass.masthead(c), (324, 102))
            status = "RECON ACTIVE" if app.recon_running else "FIELD STATION  /  GPS FIX" if ready else "FIELD STATION  /  GPS SEARCH"
            title = "Reconnaissance live" if app.recon_running else "Chart the airwaves"
            ink = CYAN if app.recon_running else GREEN if ready else AMBER
            live.dot(c, 54, 134, ink, 9, app.recon_running or not ready)
            c.put((72, 134), status, self.monob, ink, "lm")
            c.text((44, 158), title, font("display", 43), TEXT, width=650)
            enabled = len(set(app.cfg.get("drive_alert_types", ()))) if app.cfg.get("drive_alerts", True) else 0
            detail = (f"{enabled} alert categories enabled  ·  Select a workspace"
                      if ready or app.recon_running else "Recording waits for a valid GPS fix.")
            c.text((46, 217), detail, self.small, MUTED, width=650)
            self.reach(c, app, 46, 257)
            count = len(app.hw.adapters)
            c.put((446, 271), f"{count} Wi-Fi radio{'s' if count != 1 else ''}", self.tiny, MUTED, "lm")
        idle = not app.wardriving and not app.recon_running and not app.flashing()
        if idle:
            compass.mark_idle(c, 324, 102)
        symbols = []
        ground, surface, text_ink, accent = (c.hue(value) for value in (BG, SURFACE, TEXT, GOLD))
        for index, (letter, name, icon) in enumerate(screen.TILES):
            x, y = 20 + (index % screen.COLUMNS) * 249, 332 + (index // screen.COLUMNS) * 199
            width, height = 237, 185
            selected = screen.index == index
            paper = mix(accent, surface, .105) if selected else surface
            c.paste(home_icons.plate(width, height, ground, paper, c.hue(LINE), accent, selected), (x, y))
            c.put((x + width - 18, y + 18), letter, self.tiny, GOLD if selected else MUTED, "mm")
            detail, color = screen.subtitle(name, app)
            live_now = (name == "Wardrive" and app.wardriving) or (name == "Recon" and app.recon_running)
            glyph = "record" if live_now and icon == "wifi" else icon
            sx, sy = x + (width - home_icons.SIZE[0]) // 2, y + 22
            symbol = home_icons.Symbol(sx, sy, index, glyph, paper, c.hue(color) if live_now else text_ink, accent)
            symbols.append(symbol)
            c.paste(symbol.draw(), (sx, sy))
            c.text((x + width / 2, y + 121), "Nodes" if name == "Node" else name, self.bold,
                   GOLD if selected else TEXT, width=width - 22, anchor="mm")
            c.text((x + width / 2, y + 158), detail, self.tiny, color, width=width - 22, anchor="mm")
            self.target((x, y, x + width - 1, y + height - 1), letter)
            if live_now:
                live.dot(c, x + 20, y + 20, RED if name == "Wardrive" else CYAN, 9, True)
        if idle:
            c.image.info["idle_symbols"] = tuple(symbols)
        c.put((24, 743), "Tap to open  ·  Arrow keys + Enter  ·  Fn + 1–6 shortcuts", self.tiny, MUTED, "lm")
        update_page.button(self, c, app, (700, 723, 1004, 763), self.tiny)

    def home_live(self, c, app, state, ready):
        """Home during a drive: the clock, the three counters and the channels at work."""
        waiting = state["waiting_for_fix"]
        label, color = ("WARDRIVE  /  WAITING FOR GPS", AMBER) if waiting else ("CURRENT WARDRIVE", GREEN)
        if state.get("error"):
            label, color = "WARDRIVE  /  RECORDING ERROR", RED
        elif not waiting and not state.get("gps_usable", ready):
            local = state.get("log_without_fix", "off") != "off"
            label, color = "WARDRIVE  /  LOCAL RECORDING" if local else "WARDRIVE  /  GPS PAUSED", AMBER
        box = (20, 94, 1004, 310)
        live.card(c, box, color, radius=18)
        live.dot(c, 50, 124, color, 9, True)
        c.put((68, 124), label, self.monob, color, "lm")
        c.text((44, 144), "Waiting for a fix" if waiting else clock(app.drive.elapsed()), font("display", 42), TEXT, width=390)
        for i, (label, value, color) in enumerate((("Wi-Fi", state["wifi"], GOLD), ("Bluetooth", state["ble"], live.BT),
                                                  ("Logged", state["rows"], GREEN))):
            x = 46 + i * 132
            c.text((x, 208), f"{value:,}", font("display", 29), color, width=124)
            c.text((x, 249), label, self.tiny, MUTED)
        c.text((46, 278), "View the live channels  ›", self.tiny, TEXT)
        survey = self.survey_of(app)
        self.spectrum.place(c, (452, 116, 984, 262), survey)
        lanes = self.spectrum.lanes
        for band in live.BANDS:
            a, b, _ = lanes[band]
            c.put((452 + a, 282), band, self.monob, live.band_color(band), "lm")
            c.put((452 + b, 282), f"{state['bands'].get(band, 0):,}", self.monob, TEXT, "rm")
        self.callback(box, lambda: app.navigate("Wardrive"))

    def standby(self, c, app):
        """Everything a drive needs, checked before it starts."""
        self.heading(c, "Wardrive", "Everything this drive will use. Change any of it under Hardware or Settings.")
        fix = app.gps.snapshot()
        bands = [band for band in live.BANDS if any(band in a.get("bands", ()) for a in app.hw.adapters)]
        radios = len(app.hw.adapters)
        blue = [r["name"] for r in app.hw.bluetooth]
        satellites = fix.get("satellites")
        problem, country = getattr(app, "scan_problem", None), getattr(app, "scan_country", "")
        channels = ("Country " + country if country not in ("", "00") else "Choose your country: 6 GHz stays off without one") \
            if problem == "" else problem or "Checking"
        rows = (
            ("pin", "GPS", ("Fix" + (f"  ·  {satellites} satellites" if satellites else "")) if fix.get("valid") else
             "Waiting for a fix. Recording starts by itself when it comes.", GREEN if fix.get("valid") else AMBER),
            ("wifi", "Wi-Fi", f"{radios} radio{'s' if radios != 1 else ''} sharing every channel" if radios and problem == "" else
             f"{radios} radio{'s' if radios != 1 else ''}" if radios else "Plug in a Wi-Fi adapter", GREEN if radios else AMBER),
            ("bluetooth", "Bluetooth", "Off in Settings" if not app.cfg.get("ble", True) else
             "Listening all the time on " + " + ".join(blue) if blue and problem == "" else " + ".join(blue) if blue else "No Bluetooth radio",
             GREEN if blue and app.cfg.get("ble", True) else AMBER),
            ("tower", "Channels", channels, GREEN if problem == "" and country not in ("", "00") else
             MUTED if problem is None else AMBER),
        )
        for index, (icon, name, words, color) in enumerate(rows):
            y = 176 + index * 92
            live.card(c, (LEFT, y, RIGHT, y + 80))
            live.icon(c, icon, LEFT + 24, y + 24, 32, GOLD)
            c.put((LEFT + 80, y + 27), name, self.bold, TEXT, "lm")
            c.text((LEFT + 80, y + 55), words, self.tiny, MUTED if color == GREEN else color, width=600, anchor="lm")
            live.dot(c, RIGHT - 30, y + 40, color, 11, color == GREEN)
            if name == "Wi-Fi":
                x = RIGHT - 60 - 64 * len(bands)
                for band in bands:
                    live.tag(c, (x, y + 15, x + 54, y + 41), band, live.band_color(band), font("monob", 15))
                    x += 64
        box = (LEFT, 566, RIGHT, 650)
        live.card(c, box, GOLD, True, radius=18)
        words = "Start wardrive"
        face = font("display", 30)
        left = (LEFT + RIGHT - c.text_width(words, face) - 48) / 2
        live.icon(c, "record", left, 591, 34, RED)
        c.put((left + 48, 608), words, face, GOLD, "lm")
        self.callback(box, app.start_wardrive)
        c.text((LEFT + 7, 676), "Logs, alerts and uploads follow your saved settings. Press Enter to start.", self.tiny, MUTED)

    def list_page(self, c, screen, rows, title, *, visible=9, headers=()):
        """Rows to choose from. A header is a caption of its own, never a row that looks like one."""
        self.heading(c, title)
        screen.VISIBLE = visible
        screen.clamp(len(rows), visible)
        first = 148
        for offset, (label, detail) in enumerate(rows[screen.top:screen.top + visible]):
            index, y = screen.top + offset, first + offset * 59
            if index in headers:
                c.put((LEFT + 8, y + 37), label, font("monob", 16), GOLD, "lm")
                left = LEFT + 20 + round(c.text_width(label, font("monob", 16)))
                c.line((left, y + 37, RIGHT - 40, y + 37), fill=LINE)
                continue
            selected = index == screen.index
            live.card(c, (LEFT, y, RIGHT - 36, y + 52), GOLD if selected else None, selected, radius=11, weight=1)
            if selected:
                c.rect((LEFT, y + 13, LEFT + 4, y + 39), fill=GOLD, radius=2)
            c.text((LEFT + 20, y + 26), label, self.small, TEXT, width=455 if detail else 690, anchor="lm")
            c.text((RIGHT - 76, y + 26), detail, self.tiny, GOLD, width=215, anchor="rm")
            x = RIGHT - 58
            c.line((x, y + 20, x + 6, y + 26, x, y + 32), fill=GOLD if selected else MUTED, width=2)
            self.row_target((LEFT, y, RIGHT - 36, y + 52), index)
        self.scrollbar(c, screen, len(rows), visible, first, first + visible * 59 - 7)

    def radio_page(self, c, app, screen):
        """The receivers beyond Wi-Fi and Bluetooth, each with what it needs and whether it is there."""
        entries = radio_screens.entries(app)
        self.heading(c, "Radio", "Aircraft, mesh and audio receivers on USB.")
        screen.VISIBLE = visible = 4
        screen.clamp(len(entries), visible)
        for offset, (key, label, icon, detail) in enumerate(entries[screen.top:screen.top + visible]):
            index, y = screen.top + offset, 170 + offset * 140
            selected = index == screen.index
            box = (LEFT, y, RIGHT - 36, y + 126)
            live.card(c, box, GOLD if selected else None, selected, radius=16)
            live.icon(c, icon, LEFT + 30, y + 37, 52, GOLD if selected else TEXT)
            c.text((LEFT + 112, y + 43), label, self.title, TEXT, width=360, anchor="lm")
            words, color = radio_screens.value(app, key)
            c.text((RIGHT - 62, y + 43), words, self.tiny, color, width=220, anchor="rm")
            about = {"aircraft": "ADS-B aircraft, saved for WDGWars and Wardrift. Needs an RTL-SDR.",
                     "lora": "Mesh nodes, saved for WDGWars and Wardrift. Needs USB LoRa.",
                     "listen": "FM, air band and more. Needs an RTL-SDR.",
                     "stick": "Receiver details and a health check."}.get(key, detail)
            c.text((LEFT + 112, y + 82), about, self.tiny, MUTED, width=590, anchor="lm")
            self.row_target(box, index)
        self.scrollbar(c, screen, len(entries), visible, 170, 170 + visible * 140 - 14)

    def settings_page(self, c, app, screen):
        screen.skip_headers(1)
        rows = [(label, screen.value(app, key) if key else "") for key, label, _, _ in screen.items]
        self.list_page(c, screen, rows, "Settings", visible=8,
                       headers={i for i, item in enumerate(screen.items) if item[0] is None})
        update_page.button(self, c, app, (RIGHT - 356, 88, RIGHT - 36, 138), self.small)
        key, _, _, detail = screen.items[screen.index]
        locked = screen.locked(app, key)
        text = "Stop %s to change this setting." % locked if locked else screen.helper_words(app, key) or detail
        for index, line in enumerate(c.wrap(text, 745, self.tiny)[:3]):
            c.text((LEFT + 8, 638 + index * 26), line, self.tiny, AMBER if locked else MUTED)

    def shortcuts_page(self, c, app, screen):
        self.heading(c, "Keyboard shortcuts", "Stock keyboard: Fn + 1–6. Optional app bank: the six symbol keys.")
        for index, (key, symbol) in enumerate(zip(KEYS, SYMBOLS)):
            y, selected = 172 + index * 74, index == screen.index
            box = (LEFT, y, RIGHT - 12, y + 63)
            live.card(c, box, GOLD if selected else None, selected)
            live.tag(c, (LEFT + 16, y + 15, LEFT + 120, y + 47), symbol, GOLD, font("monob", 16))
            live.tag(c, (LEFT + 130, y + 15, LEFT + 214, y + 47), "Fn + %d" % (index + 1), MUTED, font("monob", 15))
            c.text((LEFT + 238, y + 31), app.shortcuts.bindings[key], self.small, TEXT, width=420, anchor="lm")
            c.put((RIGHT - 34, y + 31), "Change", self.tiny, GOLD, "rm")
            self.callback(box, lambda index=index: screen.choose(app, index))
        c.text((LEFT + 8, 640), "Stock top-row hardware functions remain with the device firmware.", self.tiny, MUTED)
        c.text((LEFT + 8, 668), "Shortcuts open pages; they do not silently start or stop recording.", self.tiny, MUTED)

    def health_page(self, c, app, screen):
        self.heading(c, "TypixDeck device health", "Use the Typix factory OS and its board support packages.")
        rows = [("phone", "Display", "1024 × 768 · touch / pointer / keyboard"),
                ("bolt", "Battery", "STC3117 kernel driver" if app.hw.battery else "No valid kernel battery reading"),
                ("speaker", "Audio", "USB audio through the desktop sound server"),
                ("chip", "Management MCU", "Reserved for Typix power, audio and telemetry"),
                ("sliders", "GPIO caps", "Not used by this application")]
        for index, (icon, label, text) in enumerate(rows):
            y = 168 + index * 86
            live.card(c, (LEFT, y, RIGHT, y + 76))
            live.icon(c, icon, LEFT + 24, y + 23, 30, GOLD)
            c.put((LEFT + 78, y + 25), label, self.bold, TEXT, "lm")
            c.text((LEFT + 78, y + 53), text, self.tiny, MUTED, width=680, anchor="lm")
        self.button(c, (LEFT, 612, RIGHT, 674), "Preview alert sound",
                    lambda: controls.send(screen, app, "P"), True, icon="speaker")
        c.text((LEFT + 8, 696), "A successful playback request is not proof that the speakers are audible.", self.tiny, MUTED)

    def hardware_page(self, c, app, screen):
        from quartermaster.ui.screens.radio_assignments import choose_radio
        cards = app.scan_cards(screen.cards(app))
        self.heading(c, "Hardware", "Tap a radio to choose its bands or its Bluetooth role.")
        screen.VISIBLE = visible = 5
        screen.top = max(0, min(screen.top, max(0, len(cards) - visible)))
        for offset, item in enumerate(cards[screen.top:screen.top + visible]):
            y = 168 + offset * 113
            kind = item.get("tag", "")
            title, detail = item.get("title", ""), item.get("detail", "")
            if kind == "LORA":
                title = "USB LoRa receivers"
                if not app.cap.found:
                    detail = "Connect a supported Meshtastic or MeshCore USB receiver."
            box = (LEFT, y, RIGHT - 35, y + 102)
            self.radio_card(c, dict(item, title=title, detail=detail), box, self.tiny)
            radio = item.get("radio")
            if radio is not None:
                self.callback(box, lambda radio=radio: choose_radio(app, radio))
        self.scrollbar(c, screen, len(cards), visible, 168, 168 + visible * 113 - 11)

    def form_page(self, c, app, screen):
        temporary = LiteUI()
        temporary.view = screen
        panel = Canvas((720, 720))
        controls.render(temporary, panel, app, screen)
        self.project(c, panel.image, temporary, (0, 64, 720, 648))

    def core_page(self, c, app, picture):
        if picture is None:
            return
        temporary = LiteUI()
        temporary.view = app.screen
        temporary.core_info = picture.info.get("list_scroll")
        temporary.panel_targets(app.screen, app)
        self.node_targets(temporary, app)
        scale = picture.width / gfx.W
        crop = (0, round((gfx.STATUS_H + 1) * scale), picture.width, round((gfx.H - gfx.FOOTER_H) * scale))
        # Legacy hitboxes are in a 720 px frame with a 64 px header.
        for index, (box, name) in enumerate(temporary.targets):
            x0, y0, x1, y1 = box
            k = scale / (720 / gfx.W)
            temporary.targets[index] = ((x0 * k, (y0 - 64) * k + crop[1],
                                          x1 * k, (y1 - 64) * k + crop[1]), name)
        info = picture.info.get("list_scroll")
        if info and info[0] is app.screen:
            _, count, visible, x, y0, y1 = info
            h = max(36 / scale, (y1 - y0) * min(1, visible / max(1, count)))
            y = y0 + (y1 - y0 - h) * app.screen.top / max(1, count - visible)
            if count > visible:
                temporary.scroll = {"box": ((x - 10) * scale, y0 * scale, (x + 2) * scale, y1 * scale),
                                    "thumb": (y * scale, h * scale), "count": count, "visible": visible,
                                    "top": app.screen.top, "row": (y1 - y0) * scale / visible}
        self.project(c, picture, temporary, crop)

    @staticmethod
    def node_targets(temporary, app):
        from quartermaster.ui.screens import nodes
        from quartermaster.ui.screens.base import TOP as CORE_TOP
        screen = app.screen
        if isinstance(screen, nodes.Nodes):
            count, top, step = len(screen.rows(app)), CORE_TOP, 17
        elif isinstance(screen, nodes.NodeDetail):
            node = screen.node(app)
            count = len(screen.actions(node, app)) if node is not None else 0
            top, step = CORE_TOP + 40, 15
        elif isinstance(screen, nodes.Pairing):
            count, top, step = len(screen.rows(app)), CORE_TOP + 44, 17
        else:
            return
        k = 720 / gfx.W
        for row in range(min(screen.VISIBLE, max(0, count - screen.top))):
            y = 64 + (top + row * step - gfx.STATUS_H - 1) * k
            temporary.row_target((4 * k, y, 315 * k, y + (step - 1) * k), screen.top + row)

    def project(self, c, image, temporary, crop):
        panel = image.crop(crop)
        scale = min((RIGHT - LEFT) / panel.width, (BOTTOM - TOP) / panel.height)
        width, height = round(panel.width * scale), round(panel.height * scale)
        x, y = LEFT + (RIGHT - LEFT - width) // 2, TOP + (BOTTOM - TOP - height) // 2
        c.paste(panel.resize((width, height), Image.Resampling.LANCZOS), (x, y))

        def box(rect):
            return (x + (rect[0] - crop[0]) * scale, y + (rect[1] - crop[1]) * scale,
                    x + (rect[2] - crop[0]) * scale, y + (rect[3] - crop[1]) * scale)
        for rect, name in temporary.targets:
            if name in temporary.callbacks:
                self.callback(box(rect), temporary.callbacks[name])
            elif name in temporary.bindings:
                remapped = "TAP_%x_%d" % (id(self.view), len(self.bindings))
                self.bindings[remapped] = temporary.bindings[name]
                self.target(box(rect), remapped)
            else:
                self.target(box(rect), name)
        if temporary.scroll:
            old = temporary.scroll
            self.scroll = dict(old, box=box(old["box"]), row=old["row"] * scale,
                               thumb=(y + (old["thumb"][0] - crop[1]) * scale, old["thumb"][1] * scale))

    def scrollbar(self, c, screen, count, visible, top, bottom):
        if count <= visible:
            return
        height = max(42, (bottom - top) * visible / count)
        y = top + (bottom - top - height) * screen.top / max(1, count - visible)
        c.rect((RIGHT - 18, top, RIGHT - 14, bottom), fill=LINE, radius=2)
        c.rect((RIGHT - 21, round(y), RIGHT - 11, round(y + height)), fill=GOLD, radius=5)
        self.scroll = {"box": (RIGHT - 34, top, RIGHT, bottom), "thumb": (y, height),
                       "count": count, "visible": visible, "top": screen.top, "row": (bottom - top) / visible}

    def notice_banner(self, c, app, banners):
        import time
        toast = app.toast_text and time.monotonic() < app.toast_until
        view = None if toast else alert_view.current(app, banners)
        text, color = self._message(app, banners)
        if not text:
            return
        c.image.info.pop("idle_dial", None)
        c.image.info.pop("idle_symbols", None)
        left = 20 if isinstance(app.screen, screens.Home) else LEFT
        if view is not None:
            # Match the Cardputer placement: top alerts leave drive counters visible.
            y = (462 if isinstance(app.screen, screens.Wardrive) else TOP) if app.cfg.get("alert_place") == "top" else \
                604 if isinstance(app.screen, (screens.Wardrive, recon_screens.Recon)) else BOTTOM - 146
            self.clear_live(c, y, y + 146)
            alert_view.paint(self, c, app, view, left, RIGHT, y)
            return
        lines = c.wrap(text, RIGHT - left - 32, self.small)[:3]
        height = len(lines) * 28 + 24
        y = TOP if app.cfg.get("alert_place") == "top" else BOTTOM - height
        self.clear_live(c, y, y + height)
        c.image.info["feedback_blocker"] = (left, y, RIGHT, y + height)
        c.rect((left, y, RIGHT, y + height), fill=SURFACE, outline=color, radius=12, width=2)
        for index, line in enumerate(lines):
            c.text((left + 16, y + 10 + index * 28), line, self.small, color)
        self.target((left, y, RIGHT, y + height), "NOTICE")

    def translate(self, keys, app):
        for key in keys:
            action = app.shortcuts.action(key, text_mode=app.screen.text_mode, modal=isinstance(app.screen, screens.Modal))
            if action:
                app.navigate(action)
                app.dirty = True
                continue
            if key.name.startswith("F") and key.name[1:].isdigit():
                continue
            yield from super().translate([key], app)

    def notice(self, text):
        c = Canvas((WIDTH, HEIGHT))
        c.text((70, 100), "Quartermaster Typix", font("display", 38), GOLD)
        for index, line in enumerate(c.wrap(text, 880, self.title)):
            c.text((70, 220 + index * 40), line, self.title, TEXT)
        return c.image

    def saving(self, text):
        """Indeterminate save status; only the SDL rim moves, never the spyglass."""
        c = Canvas((WIDTH, HEIGHT))
        c.text((WIDTH // 2, 108), "Q U A R T E R M A S T E R", self.monob, GOLD, anchor="mm")
        c.rect((192, 162, 832, 626), fill=SURFACE, outline=LINE, radius=22)
        c.text((WIDTH // 2, 201), "RECORDING ARCHIVE", self.mono, MUTED, anchor="mm")
        x, y = WIDTH // 2 - compass.HALF, 242
        c.paste(compass.dial(c), (x, y))
        c.text((WIDTH // 2, 475), text, self.title, TEXT, width=580, anchor="mm")
        c.text((WIDTH // 2, 522), "Writing logs and releasing radios", self.small, MUTED, anchor="mm")
        c.line((368, 562, 656, 562), fill=LINE)
        c.text((WIDTH // 2, 591), "Keep the device powered on", self.tiny, MUTED, anchor="mm")
        c.image.info["idle_dial"] = (x, y, c.hue(GOLD))
        return c.image
