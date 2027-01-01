"""Handheld-only system shortcuts inside Lite Settings."""

from quartermaster.ui.screens.settings import Settings

from qmlite.utilities import TOOLS
from qmlite import hackrf_aircraft
from qmupdate import page as update_page


class HandheldSettings(Settings):
    """Keep stock Settings intact outside of the dedicated session."""

    def __init__(self, *, utilities=True, packaged=False, **kwargs):
        super().__init__(**kwargs)
        self.items = [(key, label, choices, help_line) for key, label, choices, help_line in self.items
                      if key not in ("gps_power", "top_port", "top_usb", "top_board", "top_board_status",
                                     "top_module", "usb_warn_ma", "system_clock",
                                     "adsb_source", "adsb_hackrf_serial", "adsb_adsbee_serial")]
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
        aircraft = next(i for i, item in enumerate(self.items) if item[0] == "adsb") + 1
        self.items[aircraft:aircraft] = [
            ("adsb_source", "Aircraft receiver", [("auto", "Auto (RTL-SDR / system)"), ("hackrf", "HackRF (experimental)")],
             "HackRF receives 1090 MHz only. Put PortaPack in HRF mode. Requires hackrf and compatible dump1090-fa. "
             "The experimental 2.4 MS/s path has not been measured for sensitivity."),
            ("adsb_hackrf_serial", "HackRF device", None,
             "Choose the receiver by its USB serial. Only connected works when exactly one HackRF is present.")]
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
        if packaged:
            self.items = [item for item in self.items if item[0] != update_page.ROW[0]]
            self.items[1:1] = [update_page.ROW, update_page.WATCH]

    @staticmethod
    def value(app, key):
        if key in ("check_updates", "update_watch"):
            return update_page.value(app, key)
        if key == "adsb_source":
            return "HackRF (experimental)" if hackrf_aircraft.source(app.cfg) == "hackrf" else "Auto (RTL-SDR / system)"
        if key == "adsb_hackrf_serial":
            return hackrf_aircraft.serial(app.cfg)[-8:] or "Only connected"
        return "Open" if key in TOOLS or key in ("cm5_audio", "cm5_controls") else Settings.value(app, key)

    def locked(self, app, key):
        if key in hackrf_aircraft.SETTINGS:
            if app.wardriving:
                return "the wardrive"
            if app.sky is not None:
                return "the aircraft viewer"
        return super().locked(app, key)

    def handle(self, key, app):
        name = self.items[self.index][0]
        if name == "check_updates" and app.package and key.name in ("ENTER", "SPACE", "LEFT", "RIGHT"):
            if not key.repeat and key.name in ("ENTER", "SPACE"):
                app.open_updates()
            return True
        if name == "adsb_hackrf_serial" and key.name in ("ENTER", "SPACE", "LEFT", "RIGHT"):
            if key.repeat:
                return True
            if self.locked(app, name):
                app.toast("Stop %s to change this" % self.locked(app, name))
                return True
            from quartermaster.ui.screens.dialogs import Picker
            chosen = hackrf_aircraft.serial(app.cfg)
            choices = [("", "Only connected", "Requires exactly one HackRF")]
            choices += [(row["serial"], row["label"], row["serial"]) for row in hackrf_aircraft.hackrf.devices()]
            if chosen and not any(value == chosen for value, _, _ in choices):
                choices.append((chosen, "Not connected", chosen))
            app.push(Picker("HackRF device", choices, chosen, lambda value: app.change(name, value)))
            return True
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
