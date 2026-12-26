"""TypixDeck's 4:3 interface. Collection state is read, never changed by drawing."""

from PIL import Image, ImageDraw
from qmlite import compass, controls, home_icons, keyboard
from qmlite.render import LiteUI
from quartermaster.ui import gfx, radio_screens, screens
from quartermaster.ui.gfx import (Canvas, font, BG, SURFACE, SURFACE_2, GOLD, TEXT, MUTED, LINE,
                                 GREEN, AMBER, RED, CYAN, BAND_COLOR, clock, mix)
from quartermaster.logbook.tracker import WIFI
from quartermaster.ui.channel_priority import phase_words
from quartermaster.ui.screens.wardrive import gps_wait
from quartermaster.ui.wifi_text import network_title
from quartermaster.ui.screens.base import Screen
from quartermaster.ui.screens.dialogs import Picker
from quartermaster.ui.screens.settings import Settings
from quartermaster.ui.screens.radio_assignments import RadioAssignments, assignment_words
from quartermaster.ui.screens.homewifi import HomeWifi
from quartermaster.ui.screens.sounds import MySounds
from qtypix.settings import ShortcutSettings, DeviceHealth
from qtypix.shortcuts import KEYS, SYMBOLS
from qtypix import alert_view

WIDTH, HEIGHT = 1024, 768
LEFT, RIGHT, TOP, BOTTOM = 218, 1004, 94, 740
PANE = (LEFT, TOP, RIGHT, BOTTOM)
NAV = ("Home", "Wardrive", "Recon", "Radio", "Hardware", "Logs", "Stats", "Node", "Settings")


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
    def __init__(self):
        super().__init__(WIDTH)
        self.title, self.body = font("bold", 27), font("ui", 24)
        self.small, self.tiny = font("ui", 21), font("ui", 17)
        self.focus = keyboard.Focus()

    def native(self, screen, app):
        return isinstance(screen, (screens.Home, screens.Wardrive, Standby, Settings, Picker,
                                   screens.Hardware, radio_screens.RadioMenu, RadioAssignments, HomeWifi, MySounds,
                                   ShortcutSettings, DeviceHealth)
                          + controls.NATIVE) and not getattr(screen, "lora_only", False)

    def button(self, c, box, label, action, selected=False):
        c.rect(box, fill=SURFACE_2 if selected else SURFACE, outline=GOLD if selected else LINE, radius=12)
        c.text(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), label, self.small,
               GOLD if selected else TEXT, width=box[2] - box[0] - 22, anchor="mm")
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

    def chrome(self, c, app, modal, drive_state=None):
        c.rect((0, 0, WIDTH, 76), fill=SURFACE)
        c.paste(c.art("quartermaster-logo-dark.png", (52, 40)), (20, 17))
        c.put((84, 27), "QUARTERMASTER", font("display", 29), TEXT, "lm")
        c.put((85, 53), "T Y P I X D E C K", font("monob", 12), GOLD, "lm")
        fix = app.gps.snapshot()
        if app.wardriving:
            if drive_state.get("error"):
                status, color = "RECORDING ERROR", RED
            elif drive_state["waiting_for_fix"]:
                status, color = "WAITING FOR GPS", AMBER
            elif not drive_state.get("gps_usable", fix.get("valid")):
                status = "LOCAL RECORDING" if drive_state.get("log_without_fix", "off") != "off" else "GPS PAUSED"
                color = AMBER
            else:
                status, color = "RECORDING  " + clock(app.drive.elapsed()), GREEN
        elif app.recon_running:
            status, color = "RECON ACTIVE", CYAN
        else:
            status, color = ("GPS FIX", GREEN) if fix.get("valid") else ("GPS SEARCHING", AMBER)
        c.put((590, 38), status, self.mono, color, "mm")
        reading = app.hw.battery
        if reading:
            c.put((793, 38), ("+" if reading["charging"] else "") + str(reading["percent"]) + "%",
                  self.monob, GREEN if reading["charging"] else AMBER if reading["percent"] <= 20 else TEXT, "rm")
        if not isinstance(app.screen, screens.Home):
            self.button(c, (810, 14, 898, 62), "Back", lambda: controls.send(app.screen, app, "ESC"))
        self.button(c, (910, 14, 1004, 62), "More", lambda: controls.actions(self, app, app.screen))
        if isinstance(app.screen, screens.Home):
            return
        c.line((196, 94, 196, 740), fill=LINE)
        section = self.section(app)
        for index, name in enumerate(NAV):
            y = 97 + index * 62
            active = name == section
            box = (12, y, 184, y + 51)
            if modal:
                c.text((28, y + 25), "Nodes" if name == "Node" else name, self.small, MUTED, anchor="lm")
            else:
                self.button(c, box, "Nodes" if name == "Node" else name,
                            lambda name=name: app.navigate(name), active)
        c.text((24, 691), "Fn + 1–6", self.tiny, GOLD)
        c.text((24, 716), "App shortcuts", self.tiny, MUTED)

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
        elif isinstance(screen, Settings):
            self.settings_page(c, app, screen)
        elif isinstance(screen, Picker):
            self.list_page(c, screen, [(label, detail) for _, label, detail in screen.options], screen.title)
        elif isinstance(screen, ShortcutSettings):
            self.shortcuts_page(c, app, screen)
        elif isinstance(screen, DeviceHealth):
            self.health_page(c, app, screen)
        elif isinstance(screen, screens.Hardware):
            self.hardware_page(c, app, screen)
        elif isinstance(screen, radio_screens.RadioMenu):
            entries = radio_screens.entries(app)
            self.list_page(c, screen, [(entry[1], "") for entry in entries], "Radio")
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
        c.text((LEFT + 10, TOP + 4), title, self.title, TEXT, width=RIGHT - LEFT - 20)
        if detail:
            c.text((LEFT + 10, TOP + 43), detail, self.tiny, MUTED, width=RIGHT - LEFT - 20)

    def home_page(self, c, app, screen, drive_state):
        ready = app.gps.snapshot().get("valid")
        c.rect((20, 94, 1004, 310), fill=mix(BG, SURFACE, .44), outline=LINE, radius=18)
        # Reuse Lite's original chart, compass and logo without stretching them.
        c.paste(compass.masthead(c), (324, 102))
        if app.wardriving:
            waiting = drive_state["waiting_for_fix"]
            label, color = ("WARDRIVE  /  WAITING FOR GPS", AMBER) if waiting else ("CURRENT WARDRIVE", GREEN)
            if drive_state.get("error"):
                label, color = "WARDRIVE  /  RECORDING ERROR", RED
            elif not waiting and not drive_state.get("gps_usable", ready):
                local = drive_state.get("log_without_fix", "off") != "off"
                label, color = "WARDRIVE  /  LOCAL RECORDING" if local else "WARDRIVE  /  GPS PAUSED", AMBER
            c.text((46, 115), label, self.mono, color)
            c.text((46, 150), "Waiting for a fix" if waiting else clock(app.drive.elapsed()), font("display", 38), TEXT)
            for i, (label, value, color) in enumerate((("Wi-Fi", drive_state["wifi"], GOLD),
                    ("Bluetooth", drive_state["ble"], CYAN), ("Logged rows", drive_state["rows"], GREEN))):
                x = 46 + i * 218
                c.text((x, 209), f"{value:,}", font("display", 31), color, width=196)
                c.text((x, 251), label, self.tiny, MUTED)
            c.text((46, 283), "View current session  ›", self.tiny, TEXT)
            self.callback((20, 94, 1004, 310), lambda: app.navigate("Wardrive"))
        else:
            status = "RECON ACTIVE" if app.recon_running else "FIELD STATION  /  GPS FIX" if ready else "FIELD STATION  /  GPS SEARCH"
            title = "Reconnaissance live" if app.recon_running else "Chart the airwaves"
            c.text((46, 125), status, self.mono, GREEN if ready or app.recon_running else AMBER)
            c.text((44, 170), title, font("display", 43), TEXT, width=650)
            enabled = len(set(app.cfg.get("drive_alert_types", ()))) if app.cfg.get("drive_alerts", True) else 0
            detail = (f"{enabled} alert categories enabled  ·  Select a workspace"
                      if ready or app.recon_running else "Recording waits for a valid GPS fix.")
            c.text((46, 230), detail, self.small, MUTED, width=650)
            wifi, bluetooth = len(app.hw.adapters), len(app.hw.bluetooth)
            c.text((46, 276), f"{wifi} Wi-Fi adapter{'s' if wifi != 1 else ''}  ·  "
                   f"{bluetooth} Bluetooth controller{'s' if bluetooth != 1 else ''}", self.tiny, MUTED)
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
            live = (name == "Wardrive" and app.wardriving) or (name == "Recon" and app.recon_running)
            glyph = "record" if live and icon == "wifi" else icon
            sx, sy = x + (width - home_icons.SIZE[0]) // 2, y + 22
            symbol = home_icons.Symbol(sx, sy, index, glyph, paper, c.hue(color) if live else text_ink, accent)
            symbols.append(symbol)
            c.paste(symbol.draw(), (sx, sy))
            c.text((x + width / 2, y + 121), "Nodes" if name == "Node" else name, self.bold,
                   GOLD if selected else TEXT, width=width - 22, anchor="mm")
            c.text((x + width / 2, y + 158), detail, self.tiny, color, width=width - 22, anchor="mm")
            self.target((x, y, x + width - 1, y + height - 1), letter)
        if idle:
            c.image.info["idle_symbols"] = tuple(symbols)
        c.text((24, 744), "Tap to open  ·  Arrow keys + Enter  ·  Fn + 1–6 shortcuts", self.tiny, MUTED)

    def standby(self, c, app):
        self.heading(c, "Wardrive", "Record networks with your selected radios and GPS.")
        fix = app.gps.snapshot()
        c.text((LEFT + 24, 239), "GPS ready" if fix.get("valid") else "Waiting for a valid GPS fix",
               self.title, GREEN if fix.get("valid") else AMBER)
        for index, words in enumerate(("Choose each Wi-Fi adapter's bands under Hardware.",
                                        "Wi-Fi and Bluetooth collect independently.",
                                        "GPS, logging and alerts follow your saved settings.")):
            c.text((LEFT + 24, 311 + index * 40), words, self.small, MUTED, width=730)
        self.button(c, (LEFT + 24, 503, RIGHT - 24, 577), "Start wardrive", app.start_wardrive, True)

    def drive_page(self, c, app, screen, state):
        if state is None:
            self.heading(c, "Wardrive", "No wardrive is running.")
            return
        screen.notices(app, state)
        waiting = state["waiting_for_fix"]
        usable = state.get("gps_usable", state["gps"].get("valid"))
        detail = "Waiting for GPS fix" if waiting else "Recording  ·  " + clock(app.drive.elapsed())
        if state.get("error"):
            detail = "Recording needs attention — see the message below."
        elif not waiting and not usable:
            detail = "Keeping local records only" if state.get("log_without_fix", "off") != "off" else \
                "GPS fix lost — located logging is paused."
        self.heading(c, "Wardrive", detail)
        for i, (label, value, color) in enumerate((("WI-FI", state["wifi"], GOLD), ("BLUETOOTH", state["ble"], CYAN),
                                                  ("LOGGED ROWS", state["rows"], GREEN))):
            x = LEFT + i * 263
            c.rect((x, 176, x + 249, 279), fill=SURFACE, outline=LINE, radius=13)
            c.text((x + 16, 190), label, self.mono, MUTED)
            c.text((x + 16, 217), f"{value:,}", font("display", 40), color)
        for i, band in enumerate(("2.4", "5", "6")):
            x = LEFT + i * 263
            c.text((x + 12, 298), band + " GHz", self.small, BAND_COLOR[band])
            c.text((x + 230, 298), str(state["bands"].get(band, 0)), self.monob, BAND_COLOR[band], anchor="ra")
        for i, (value, label) in enumerate(screen.LABEL.items()):
            def choose(value=value):
                screen.filter = value
                app.change("live_list", value)
            x = LEFT + i * 263
            self.button(c, (x, 345, x + 249, 393), label, choose, screen.filter == value)
        warning = screen.warning(app, state)
        if warning:
            c.text((LEFT + 12, 406), warning[0], self.tiny, warning[1], width=760)
        else:
            priority = app.drive._channel_priority_status()
            if priority:
                c.text((LEFT + 12, 406), "Channels: " + phase_words(priority), self.tiny, MUTED, width=760)
        if waiting:
            detail, hint = gps_wait(app, state)
            c.rect((LEFT, 451, RIGHT, 717), fill=SURFACE, outline=LINE, radius=13)
            c.text((LEFT + 20, 474), "RECORDING WAITS FOR GPS", self.mono, AMBER)
            for row, words in enumerate(c.wrap(detail, 730, self.small)[:2]):
                c.text((LEFT + 20, 521 + row * 29), words, self.small, TEXT)
            c.text((LEFT + 20, 590), hint, self.small, MUTED, width=730)
            c.text((LEFT + 20, 652), "The timer, counters and log start with a usable fix.", self.tiny, MUTED,
                   width=730)
            return
        c.text((LEFT + 12, 443), "RECENT OBSERVATIONS", self.mono, MUTED)
        c.text((RIGHT - 140, 443), "CH", self.mono, MUTED)
        c.text((RIGHT - 15, 443), "dBm", self.mono, MUTED, anchor="ra")
        devices = app.drive.tracker.recent(5, screen.KINDS[screen.filter])
        for index, device in enumerate(devices):
            y = 480 + index * 49
            c.line((LEFT, y - 5, RIGHT, y - 5), fill=LINE)
            wifi = device.kind == WIFI
            band = (device.band or "?") if wifi else "BT"
            color = BAND_COLOR.get(device.band, GOLD) if wifi else CYAN
            c.rect((LEFT + 12, y, LEFT + 70, y + 29), fill=SURFACE, outline=color, radius=6)
            c.text((LEFT + 41, y + 14), band, self.tiny, color, anchor="mm")
            name = network_title(device.name, getattr(device, "previous_name", ""), device.mac) if wifi else \
                device.name or device.mac
            c.text((LEFT + 82, y), name, self.small, MUTED if device.ignored else TEXT, width=480)
            c.text((RIGHT - 124, y), str(device.channel or "—"), self.mono, MUTED, anchor="ra")
            c.text((RIGHT - 15, y), str(device.rssi if device.rssi is not None else "—"), self.mono, TEXT, anchor="ra")
        if not devices:
            c.text((LEFT + 12, 490), "Listening for observations…", self.small, MUTED)

    def list_page(self, c, screen, rows, title, *, visible=9):
        self.heading(c, title)
        screen.VISIBLE = visible
        screen.clamp(len(rows), visible)
        for offset, (label, detail) in enumerate(rows[screen.top:screen.top + visible]):
            index, y = screen.top + offset, 156 + offset * 59
            selected = index == screen.index
            c.rect((LEFT, y, RIGHT - 36, y + 52), fill=SURFACE_2 if selected else SURFACE,
                   outline=GOLD if selected else LINE, radius=10)
            c.text((LEFT + 14, y + 25), label, self.small, TEXT, width=485 if detail else 710, anchor="lm")
            c.text((RIGHT - 50, y + 25), detail, self.tiny, GOLD, width=215, anchor="rm")
            self.row_target((LEFT, y, RIGHT - 36, y + 52), index)
        self.scrollbar(c, screen, len(rows), visible, 156, 156 + visible * 59)

    def settings_page(self, c, app, screen):
        screen.skip_headers(1)
        rows = [(label, screen.value(app, key) if key else "") for key, label, _, _ in screen.items]
        self.list_page(c, screen, rows, "Settings", visible=8)
        headers = {key for key, value in self.bindings.items() if screen.items[value[1]][0] is None}
        self.bindings = {key: value for key, value in self.bindings.items() if key not in headers}
        self.targets = [(rect, key) for rect, key in self.targets if key not in headers]
        key, _, _, detail = screen.items[screen.index]
        locked = screen.locked(app, key)
        text = "Stop %s to change this setting." % locked if locked else screen.helper_words(app, key) or detail
        for index, line in enumerate(c.wrap(text, 745, self.tiny)[:3]):
            c.text((LEFT + 12, 651 + index * 24), line, self.tiny, AMBER if locked else MUTED)

    def shortcuts_page(self, c, app, screen):
        self.heading(c, "Keyboard shortcuts", "Stock keyboard: Fn + 1–6. Optional app bank: the six symbol keys.")
        for index, (key, symbol) in enumerate(zip(KEYS, SYMBOLS)):
            y = 180 + index * 72
            self.button(c, (LEFT, y, RIGHT - 12, y + 60),
                        "%s  /  Fn + %d     →     %s" % (symbol, index + 1, app.shortcuts.bindings[key]),
                        lambda index=index: screen.choose(app, index), index == screen.index)
        c.text((LEFT + 10, 653), "Stock top-row hardware functions remain with the device firmware.", self.tiny, MUTED)
        c.text((LEFT + 10, 681), "Shortcuts open pages; they do not silently start or stop recording.", self.tiny, MUTED)

    def health_page(self, c, app, screen):
        self.heading(c, "TypixDeck device health", "Use the Typix factory OS and its board support packages.")
        rows = [("Display", "1024 × 768 · touch / pointer / keyboard"),
                ("Battery", "STC3117 kernel driver" if app.hw.battery else "No valid kernel battery reading"),
                ("Audio", "USB audio through the desktop sound server"),
                ("Management MCU", "Reserved for Typix power, audio and telemetry"),
                ("GPIO caps", "Not used by this application")]
        for index, (label, text) in enumerate(rows):
            y = 196 + index * 78
            c.text((LEFT + 15, y), label, self.bold, TEXT)
            c.text((LEFT + 15, y + 32), text, self.small, MUTED, width=750)
        self.button(c, (LEFT + 15, 619, RIGHT - 15, 680), "Preview alert sound",
                    lambda: controls.send(screen, app, "P"))
        c.text((LEFT + 15, 705), "A successful playback request is not proof that the speakers are audible.", self.tiny, MUTED)

    def hardware_page(self, c, app, screen):
        from quartermaster.ui.screens.radio_assignments import choose_radio
        cards = screen.cards(app)
        self.heading(c, "Hardware", "Tap a host radio to choose its scan bands or Bluetooth role.")
        screen.VISIBLE = 4
        screen.top = max(0, min(screen.top, max(0, len(cards) - 4)))
        for offset, card in enumerate(cards[screen.top:screen.top + 4]):
            y = 176 + offset * 132
            c.rect((LEFT, y, RIGHT - 35, y + 120), fill=SURFACE, outline=LINE, radius=12)
            c.text((LEFT + 15, y + 12), card.get("tag", ""), self.tiny, card.get("color", GOLD))
            title = card.get("title", "")
            detail = card.get("detail", "")
            if card.get("tag") == "LORA":
                title = "USB LoRa receivers"
                if not app.cap.found:
                    detail = "Connect a supported Meshtastic or MeshCore USB receiver."
            c.text((LEFT + 15, y + 36), title, self.bold, TEXT, width=710)
            bands = " / ".join(card.get("bands", ()))
            c.text((LEFT + 15, y + 78), (bands + " GHz · " if bands else "") + detail, self.tiny, MUTED, width=710)
            radio = card.get("radio")
            if radio is not None:
                self.callback((LEFT, y, RIGHT - 35, y + 120), lambda radio=radio: choose_radio(app, radio))
        self.scrollbar(c, screen, len(cards), 4, 176, 704)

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
        c.rect((RIGHT - 19, top, RIGHT - 13, bottom), fill=LINE, radius=3)
        c.rect((RIGHT - 25, round(y), RIGHT - 6, round(y + height)), fill=GOLD, radius=8)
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
            y = (329 if isinstance(app.screen, screens.Wardrive) else TOP) if app.cfg.get("alert_place") == "top" else BOTTOM - 146
            alert_view.paint(self, c, app, view, left, RIGHT, y)
            return
        lines = c.wrap(text, RIGHT - left - 32, self.small)[:3]
        height = len(lines) * 28 + 24
        y = TOP if app.cfg.get("alert_place") == "top" else BOTTOM - height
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
        size = 2 * compass.HALF + 1
        cx, cy = compass.CENTER
        dial = compass.masthead(c).crop((cx - compass.HALF, cy - compass.HALF,
                                        cx + compass.HALF + 1, cy + compass.HALF + 1)).convert("RGBA")
        mask = Image.new("L", dial.size)
        ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
        dial.putalpha(mask)
        x, y = WIDTH // 2 - compass.HALF, 242
        c.paste(dial, (x, y))
        c.text((WIDTH // 2, 475), text, self.title, TEXT, width=580, anchor="mm")
        c.text((WIDTH // 2, 522), "Writing logs and releasing radios", self.small, MUTED, anchor="mm")
        c.line((368, 562, 656, 562), fill=LINE)
        c.text((WIDTH // 2, 591), "Keep the device powered on", self.tiny, MUTED, anchor="mm")
        c.image.info["idle_dial"] = (x, y, c.hue(GOLD))
        return c.image
