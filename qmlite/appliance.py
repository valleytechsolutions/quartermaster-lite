"""Handheld-only system shortcuts inside Lite Settings."""

from quartermaster.ui.screens.settings import Settings

from qmlite.utilities import TOOLS


class HandheldSettings(Settings):
    """Keep stock Settings intact outside of the dedicated session."""

    def __init__(self, *, utilities=True, **kwargs):
        super().__init__(**kwargs)
        self.items = [(key, label, choices, help_line) for key, label, choices, help_line in self.items
                      if key not in ("gps_power", "top_port", "top_usb")]
        for i, (key, label, choices, help_line) in enumerate(self.items):
            if key == "gps_source":
                choices = [(value, name) for value, name in choices if value != "/dev/ttyS0"]
                help_line = "Auto finds a supported USB GPS receiver or uses gpsd."
            elif key == "lora":
                help_line = "Auto uses a supported USB LoRa radio. MeshStick and MeshToad use the shared mesh listener."
            elif key == "country":
                help_line = "Choose where you are using the device. Sets the legal Wi-Fi and LoRa radio region."
                if utilities:
                    choices = [(value, name) for value, name in choices if value != "01"]
            elif key == "ble":
                help_line = "Collect Bluetooth LE advertisements with the selected BlueZ controller and supported nodes."
            self.items[i] = (key, label, choices, help_line)
        self.items[:0] = [(None, "HACKBERRY CM5", None, "")] + ([
            (key, label, None, "Open %s. Close its window to return here." % label)
            for key, (label, _) in TOOLS.items()
        ] if utilities else [])
        network = next(item for item in self.items if item[0] == "home_wifi")
        self.items.remove(network)
        self.items.insert(3 if utilities else 1, network)
        self.items.insert(4 if utilities else 2, ("cm5_audio", "Speakers & audio", None,
                                                "Pair the Hackberry Bluetooth speaker, check output and preview sounds."))
        self.items.insert(5 if utilities else 3, ("cm5_controls", "Keyboard & touch", None,
                                                 "Q20 pointer modes, touch navigation and text editing."))

    @staticmethod
    def value(app, key):
        return "Open" if key in TOOLS or key in ("cm5_audio", "cm5_controls") else Settings.value(app, key)

    def handle(self, key, app):
        name = self.items[self.index][0]
        if name == "cm5_controls" and key.name in ("ENTER", "SPACE", "LEFT", "RIGHT"):
            if not key.repeat and key.name not in ("LEFT", "RIGHT"):
                from qmlite.keyboard import Controls
                app.push(Controls())
            return True
        if name == "cm5_audio" and key.name in ("ENTER", "SPACE", "LEFT", "RIGHT"):
            if not key.repeat and key.name not in ("LEFT", "RIGHT"):
                from qmlite.audio import Speakers
                app.push(Speakers())
                app.audio.refresh(app)
            return True
        if name in TOOLS and key.name in ("ENTER", "SPACE", "LEFT", "RIGHT"):
            if not key.repeat and key.name not in ("LEFT", "RIGHT"):
                app.utilities.launch(name, app)
            return True
        return super().handle(key, app)
