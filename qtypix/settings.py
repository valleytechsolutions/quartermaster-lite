"""Typix settings retain core radio guards and avoid unrelated GPIO controls."""

from quartermaster.system import config
from quartermaster.ui.screens.base import Screen
from quartermaster.ui.screens.dialogs import Picker
from quartermaster.ui.screens.settings import Settings
from qmupdate import page as update_page
from qtypix.shortcuts import ACTIONS, KEYS, SYMBOLS


class TypixSettings(Settings):
    def __init__(self, app=None):
        super().__init__(diy=True, updates=False, waveshare=False, cardputer=False)
        self.items[0:0] = [(None, "TYPIXDECK", None, ""), update_page.ROW, update_page.WATCH,
                          ("typix_shortcuts", "Keyboard shortcuts", None,
                           "Assign six app shortcuts. Stock keyboard: Fn + 1–6. Hardware keys keep their functions."),
                          ("typix_health", "Device health & audio", None,
                           "Check the vendor audio driver, battery service and input requirements.")]
        # DIY's cap-only setting was hidden; Typix has supported USB receivers instead.
        entry = next(item for _, items in config.SECTIONS for item in items if item[0] == "lora")
        self.items.insert(6, ("lora", "USB LoRa reception", entry[2],
                             "Listen with a MeshStick, a MeshToad or a board with LoRaPipe. No GPIO cap is used."))
        if app is not None:
            self.items = app.scan_items(self.items)

    @staticmethod
    def value(app, key):
        if key in ("check_updates", "update_watch"):
            return update_page.value(app, key)
        return "Open" if key.startswith("typix_") else Settings.value(app, key)

    def handle(self, key, app):
        name = self.items[self.index][0]
        if name == "check_updates" and key.name in ("ENTER", "SPACE", "LEFT", "RIGHT"):
            if not key.repeat and key.name in ("ENTER", "SPACE"):
                app.open_updates()
            return True
        if name in ("typix_shortcuts", "typix_health") and key.name in ("ENTER", "SPACE", "LEFT", "RIGHT"):
            if not key.repeat and key.name in ("ENTER", "SPACE"):
                app.push(ShortcutSettings() if name == "typix_shortcuts" else DeviceHealth())
            return True
        return super().handle(key, app)


class ShortcutSettings(Screen):
    title = "KEYBOARD SHORTCUTS"
    index = 0
    top = 0

    def choose(self, app, index):
        key = KEYS[index]

        def selected(action):
            previous = app.shortcuts.bindings[key]
            app.shortcuts.bindings[key] = action
            try:
                app.shortcuts.save()
            except OSError:
                app.shortcuts.bindings[key] = previous
                app.toast("Could not save keyboard shortcuts. Check storage.")
        app.push(Picker(SYMBOLS[index] + " shortcut", [(a, a, "") for a in ACTIONS],
                        app.shortcuts.bindings[key], selected))

    def handle(self, key, app):
        if key.name in ("UP", "DOWN"):
            self.index = (self.index + (1 if key.name == "DOWN" else -1)) % 6
        elif key == "ENTER":
            self.choose(app, self.index)
        else:
            return super().handle(key, app)
        return True

    def hints(self, app):
        return [("OK", "Assign"), ("Esc", "Back")]


class DeviceHealth(Screen):
    title = "TYPIXDECK DEVICE HEALTH"

    def hints(self, app):
        return [("P", "Preview alert sound"), ("Esc", "Back")]

    def handle(self, key, app):
        if key == "P":
            from quartermaster.alerts import tones
            app.preview(next(iter(tones.choices())))
            return True
        return super().handle(key, app)
