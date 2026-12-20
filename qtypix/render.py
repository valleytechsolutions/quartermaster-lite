"""TypixDeck's 4:3 interface. Collection state is read, never changed by drawing."""

from PIL import Image
from qmlite import controls, keyboard
from qmlite.render import LiteUI
from quartermaster.ui import gfx, icons, radio_screens, screens
from quartermaster.ui.gfx import (Canvas, font, SURFACE, SURFACE_2, GOLD, TEXT, MUTED, LINE,
                                 GREEN, AMBER, CYAN, BAND_COLOR, clock)
from quartermaster.ui.screens.base import Screen
from quartermaster.ui.screens.dialogs import Picker
from quartermaster.ui.screens.settings import Settings
from quartermaster.ui.screens.radio_assignments import RadioAssignments, assignment_words
from quartermaster.ui.screens.homewifi import HomeWifi
from quartermaster.ui.screens.sounds import MySounds
from qtypix.settings import ShortcutSettings, DeviceHealth
from qtypix.shortcuts import KEYS, SYMBOLS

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

    def chrome(self, c, app, modal):
        c.rect((0, 0, WIDTH, 76), fill=SURFACE)
        c.paste(c.art("quartermaster-logo-dark.png", (52, 40)), (20, 17))
        c.put((84, 27), "QUARTERMASTER", font("display", 29), TEXT, "lm")
        c.put((85, 53), "T Y P I X D E C K", font("monob", 12), GOLD, "lm")
        fix = app.gps.snapshot()
        if app.wardriving:
            status = "WAITING FOR GPS" if app.drive.waiting else "RECORDING  " + clock(app.drive.elapsed())
            color = AMBER if app.drive.waiting else GREEN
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
        self.chrome(c, app, modal)
        if isinstance(screen, screens.Home):
            self.home_page(c, app, screen)
        elif isinstance(screen, Standby):
            self.standby(c, app)
        elif isinstance(screen, screens.Wardrive) and not screen.lora_only:
            self.drive_page(c, app, screen)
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
        selected = self.focus.selected(self)
        if selected:
            x, y, right, bottom = selected[0]
            c.rect((max(1, x - 2), max(1, y - 2), min(WIDTH - 2, right + 2), min(HEIGHT - 2, bottom + 2)),
                   outline=TEXT, radius=10, width=2)
        return c.image

    def heading(self, c, title, detail=""):
        c.text((LEFT + 10, TOP + 4), title, self.title, TEXT, width=RIGHT - LEFT - 20)
        if detail:
            c.text((LEFT + 10, TOP + 43), detail, self.tiny, MUTED, width=RIGHT - LEFT - 20)

    def home_page(self, c, app, screen):
        ready = app.gps.snapshot().get("valid")
        c.rect((LEFT, TOP, RIGHT, 300), fill=SURFACE, outline=LINE, radius=18)
        title = "Ready to survey" if ready else "Connect your receivers"
        detail = "Choose Wardrive when you are ready to start."
        if app.wardriving:
            title = "Waiting for GPS" if app.drive.waiting else "Wardrive in progress"
            detail = "Position-gated recording" if app.drive.waiting else clock(app.drive.elapsed()) + " elapsed"
        c.text((LEFT + 24, 119), "FIELD CONSOLE", self.mono, GOLD)
        c.text((LEFT + 24, 160), title, font("display", 39), TEXT, width=565)
        c.text((LEFT + 24, 219), detail, self.small, MUTED, width=590)
        adapters, controllers = len(app.hw.adapters), len(app.hw.bluetooth)
        c.text((LEFT + 24, 260), "%d Wi-Fi adapter%s  ·  %d Bluetooth controller%s" %
               (adapters, "" if adapters == 1 else "s", controllers, "" if controllers == 1 else "s"),
               self.tiny, MUTED)
        # Static native logo; no animation work is added to collection threads.
        c.paste(c.art("quartermaster-logo-dark.png", (116, 86)), (862, 147))
        descriptions = {"Wardrive": "Live survey & logging", "Recon": "Observations & alerts", "Logs": "Saved sessions",
                        "Radio": "Connected USB receivers", "Hardware": "Radios & assignments", "Settings": "Your preferences",
                        "Stats": "Survey statistics", "Node": "External node manager"}
        for index, (_, name, icon) in enumerate(screen.TILES):
            x, y = LEFT + (index % 4) * 199, 322 + (index // 4) * 201
            box = (x, y, x + 186, y + 185)
            c.rect(box, fill=SURFACE_2 if screen.index == index else SURFACE,
                   outline=GOLD if screen.index == index else LINE, radius=15)
            icons.draw(c, icon, x + 18, y + 19, 42, GOLD if screen.index == index else TEXT)
            c.text((x + 17, y + 91), "Nodes" if name == "Node" else name, self.bold, TEXT, width=154)
            for row, words in enumerate(c.wrap(descriptions.get(name, ""), 154, self.tiny)[:2]):
                c.text((x + 17, y + 129 + row * 22), words, self.tiny, MUTED)
            self.callback(box, lambda name=name: app.navigate(name))

    def standby(self, c, app):
        self.heading(c, "Wardrive", "Collection uses your existing radio, GPS, logging and alert settings.")
        fix = app.gps.snapshot()
        c.text((LEFT + 24, 239), "GPS ready" if fix.get("valid") else "Waiting for a valid GPS fix",
               self.title, GREEN if fix.get("valid") else AMBER)
        for index, words in enumerate(("USB adapter band assignments are under Hardware.",
                                        "The built-in Bluetooth controller remains available.",
                                        "Recording follows the core's saved GPS and logging policy.")):
            c.text((LEFT + 24, 311 + index * 40), words, self.small, MUTED, width=730)
        self.button(c, (LEFT + 24, 503, RIGHT - 24, 577), "Start wardrive", app.start_wardrive, True)

    def drive_page(self, c, app, screen):
        state = app.drive.status()
        screen.notices(app, state)
        self.heading(c, "Wardrive", "Waiting for GPS fix" if state["waiting_for_fix"] else
                     "Recording  ·  " + clock(app.drive.elapsed()))
        for i, (label, value, color) in enumerate((("WI-FI", state["wifi"], GOLD), ("BLUETOOTH", state["ble"], CYAN),
                                                  ("LOGGED ROWS", state["rows"], GREEN))):
            x = LEFT + i * 263
            c.rect((x, 176, x + 249, 279), fill=SURFACE, outline=LINE, radius=13)
            c.text((x + 16, 190), label, self.mono, MUTED)
            c.text((x + 16, 217), f"{value:,}", font("display", 40), color)
        for i, band in enumerate(("2.4", "5", "6")):
            x = LEFT + i * 263
            c.text((x + 12, 298), band + " GHz", self.small, BAND_COLOR[band])
            c.text((x + 230, 298), str(state["bands"].get(band, 0)), self.monob, TEXT, anchor="ra")
        for i, (value, label) in enumerate(screen.LABEL.items()):
            def choose(value=value):
                screen.filter = value
                app.change("live_list", value)
            x = LEFT + i * 263
            self.button(c, (x, 345, x + 249, 393), label, choose, screen.filter == value)
        warning = screen.warning(app, state)
        if warning:
            c.text((LEFT + 12, 406), warning[0], self.tiny, warning[1], width=760)
        c.text((LEFT + 12, 443), "RECENT OBSERVATIONS", self.mono, MUTED)
        c.text((RIGHT - 140, 443), "CH", self.mono, MUTED)
        c.text((RIGHT - 15, 443), "dBm", self.mono, MUTED, anchor="ra")
        devices = app.drive.tracker.recent(5, screen.KINDS[screen.filter])
        for index, device in enumerate(devices):
            y = 480 + index * 49
            c.line((LEFT, y - 5, RIGHT, y - 5), fill=LINE)
            c.text((LEFT + 12, y), device.name or device.mac, self.small, TEXT, width=560)
            c.text((RIGHT - 124, y), str(device.channel or "—"), self.mono, MUTED, anchor="ra")
            c.text((RIGHT - 15, y), str(device.rssi if device.rssi is not None else "—"), self.mono, TEXT, anchor="ra")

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
        text, color = self._message(app, banners)
        if not text:
            return
        lines = c.wrap(text, RIGHT - LEFT - 32, self.small)[:3]
        height = len(lines) * 28 + 24
        y = TOP if app.cfg.get("alert_place") == "top" else BOTTOM - height
        c.rect((LEFT, y, RIGHT, y + height), fill=SURFACE, outline=color, radius=12, width=2)
        for index, line in enumerate(lines):
            c.text((LEFT + 16, y + 10 + index * 28), line, self.small, color)
        self.target((LEFT, y, RIGHT, y + height), "BACKSPACE" if banners else "NOTICE")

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
