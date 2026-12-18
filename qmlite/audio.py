"""Hackberry Bluetooth speaker setup, separate from collection and tone playback.

The MH-M18 is a Bluetooth audio sink, not a Pi sound card. Pairing is explicit,
limited to a selected device and unavailable during collection. Discovery owns
its D-Bus connection; it never resets BlueZ or stops another client's session.
"""

import json
import os
from pathlib import Path
import re
import subprocess
import threading

from quartermaster.ui.screens.base import Screen
from quartermaster.ui.screens.dialogs import Picker

ADDRESS = re.compile(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}\Z", re.I)
SINK_UUID = "0000110b-0000-1000-8000-00805f9b34fb"
MODULE_NAME = "XWF-M18-M28-M38"


def run(args, timeout=6):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)


def objects(bus):
    import dbus
    return dbus.Interface(bus.get_object("org.bluez", "/"), "org.freedesktop.DBus.ObjectManager").GetManagedObjects(timeout=5)


def devices(tree):
    found = []
    for path, interfaces in tree.items():
        item = interfaces.get("org.bluez.Device1")
        if not item:
            continue
        address = str(item.get("Address", ""))
        name = str(item.get("Name", item.get("Alias", "Bluetooth speaker")))
        if not ADDRESS.fullmatch(address):
            continue
        if name != MODULE_NAME and SINK_UUID not in item.get("UUIDs", ()):
            continue
        found.append(dict(path=str(path), address=address, name=name, paired=bool(item.get("Paired")),
                          trusted=bool(item.get("Trusted")), connected=bool(item.get("Connected"))))
    return sorted(found, key=lambda d: (d["name"] != MODULE_NAME, d["name"], d["address"]))


class Backend:
    def inspect(self):
        import dbus
        bus = dbus.SystemBus(private=True)
        try:
            return devices(objects(bus))
        finally:
            bus.close()

    def discover(self, stop):
        import dbus
        bus = dbus.SystemBus(private=True)
        adapter, started = None, False
        try:
            tree = objects(bus)
            paths = sorted(p for p, v in tree.items() if "org.bluez.Adapter1" in v)
            if not paths:
                raise RuntimeError("No Bluetooth controller is available.")
            # A dedicated discovery connection only. BlueZ merges discovery filters.
            obj = bus.get_object("org.bluez", paths[0])
            dbus.Interface(obj, "org.freedesktop.DBus.Properties").Set(
                "org.bluez.Adapter1", "Powered", dbus.Boolean(True), timeout=5)
            adapter = dbus.Interface(obj, "org.bluez.Adapter1")
            adapter.SetDiscoveryFilter(dbus.Dictionary({"Transport": dbus.String("auto")}, signature="sv"), timeout=5)
            adapter.StartDiscovery(timeout=5)
            started = True
            stop.wait(12)
            return devices(objects(bus))
        finally:
            if started:
                try:
                    adapter.StopDiscovery(timeout=5)
                except dbus.DBusException:
                    pass
            bus.close()

    def connect(self, device, pair=False):
        address = device["address"]
        if not ADDRESS.fullmatch(address):
            raise ValueError("Invalid Bluetooth address")
        current = next((d for d in self.inspect() if d["address"] == address), None)
        if current is None:
            raise RuntimeError("Speaker disappeared. Search again.")
        if not pair and not (current["paired"] and current["trusted"]):
            raise RuntimeError("Select Pair & connect first.")
        if pair and not current["paired"]:
            result = run(["bluetoothctl", "--timeout", "35", "--agent", "NoInputNoOutput", "pair", address], 40)
            current = next((d for d in self.inspect() if d["address"] == address), None)
            if result.returncode or not current or not current["paired"]:
                raise RuntimeError("Pairing did not complete. Make the speaker available and try again.")
        if pair:
            if run(["bluetoothctl", "--timeout", "8", "trust", address], 12).returncode:
                raise RuntimeError("Could not save speaker trust.")
        result = run(["bluetoothctl", "--timeout", "12", "connect", address], 16)
        actual = next((d for d in self.inspect() if d["address"] == address), None)
        if result.returncode or not actual or not actual["connected"] or not actual["trusted"]:
            raise RuntimeError("Speaker connection failed. Check power and other paired hosts.")

    def sinks(self):
        result = run(["pactl", "--format=json", "list", "sinks"])
        if result.returncode:
            raise RuntimeError("Audio service unavailable. Restart the dedicated session.")
        return json.loads(result.stdout)

    def select_output(self, address, stop):
        for _ in range(12):
            for sink in self.sinks():
                props = sink.get("properties", {})
                addresses = (props.get("api.bluez5.address", ""), props.get("device.string", ""))
                if address.upper() not in [str(v).upper() for v in addresses]:
                    continue
                if run(["pactl", "set-default-sink", sink["name"]]).returncode:
                    raise RuntimeError("Could not select the speaker output.")
                return
            if stop.wait(1):
                return
        raise RuntimeError("Paired, but no audio output appeared. Check PipeWire Bluetooth support.")

    def status(self):
        sinks = self.sinks()
        result = run(["pactl", "get-default-sink"])
        sink = next((s for s in sinks if s.get("name") == result.stdout.strip()), None)
        if not sink or sink.get("name") == "auto_null":
            return "No audio output. Pair the internal speaker below."
        volume = sink.get("volume", {})
        percent = next(iter(volume.values()), {}).get("value_percent", "")
        return "%s · %s" % (sink.get("description", "Audio output"), "Muted" if sink.get("mute") else percent)

    def set_volume(self, value):
        if type(value) is not int or not 0 <= value <= 100:
            raise ValueError("Invalid output volume")
        if run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", str(value) + "%"]).returncode:
            raise RuntimeError("Could not change output volume.")
        return self.status()

    def toggle_mute(self):
        if run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"]).returncode:
            raise RuntimeError("Could not change output mute.")
        return self.status()


class Audio:
    def __init__(self, backend=None, path=None):
        from quartermaster.system import config
        self.backend = backend or Backend()
        self.path = Path(path) if path else config.PATH.with_name("lite-audio.json")
        self.busy = False
        self.status = "Search for the internal Bluetooth speaker, then pair it once."
        self.devices = []
        self.stop = threading.Event()
        self.thread = None

    def job(self, app, label, work, *, setup=False, after=None):
        if self.busy:
            return
        if setup and (app.wardriving or app.recon_running):
            app.toast("Stop collection before speaker setup. Playback remains available.")
            return
        self.busy, self.status = True, label
        if setup:
            app._audio_busy = True
        app.dirty = True
        def task():
            try:
                result = work()
                success = True
            except Exception as error:
                # Controlled status only; never dump device discovery or credentials to logs.
                result = str(error) if isinstance(error, RuntimeError) else "Audio setup failed. Check Bluetooth and the audio service."
                success = False
            if self.stop.is_set():
                return
            def finish():
                if self.stop.is_set():
                    return
                self.status = result
                self.busy = False
                app._audio_busy = False
                if success and after:
                    after()
                app.dirty = True
            app.on_screen_thread(finish)
        self.thread = threading.Thread(target=task, name="speaker-setup", daemon=True)
        self.thread.start()

    def search(self, app):
        def work():
            self.devices = self.backend.discover(self.stop)
            return "Select the internal speaker below." if self.devices else "No speaker found. Check power and try Search again."
        self.job(app, "Searching for Bluetooth speakers…", work, setup=True)

    def connect(self, app, device):
        def work():
            self.backend.connect(device, pair=True)
            self.backend.select_output(device["address"], self.stop)
            if self.stop.is_set():
                return "Speaker setup cancelled."
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as stream:
                json.dump({"speaker": device["address"]}, stream)
            os.replace(temporary, self.path)
            return self.backend.status() + ". Tap Preview to check the sound."
        self.job(app, "Pairing and connecting the selected speaker…", work, setup=True,
                 after=lambda: recover_player(app.player))

    def reconnect(self, app):
        try:
            address = json.loads(self.path.read_text()).get("speaker", "")
        except (OSError, ValueError, AttributeError):
            return
        if not isinstance(address, str) or not ADDRESS.fullmatch(address):
            return
        def work():
            device = next((d for d in self.backend.inspect() if d["address"] == address), None)
            if not device or not device["paired"] or not device["trusted"]:
                raise RuntimeError("Pair your speaker in Settings → Speakers & audio.")
            self.backend.connect(device, pair=False)
            self.backend.select_output(address, self.stop)
            return self.backend.status()
        # No discovery, trust changes, controller resets or scan suspension here.
        self.job(app, "Reconnecting the saved speaker…", work, after=lambda: recover_player(app.player))

    def refresh(self, app):
        self.job(app, "Checking audio output…", self.backend.status)

    def close(self):
        self.stop.set()


def recover_player(player):
    """A newly connected sink can retry immediately; preserve pending tones and their expiry."""
    with player._lock:
        player.failures, player.retry_at = 0, 0.0
    player._wake.set()


class Speakers(Screen):
    title = "SPEAKERS & AUDIO"
    refresh = 1.0

    def hints(self, app):
        return [("Esc", "Back")]

    def render(self, c, app):
        pass  # Lite draws native controls.

    def handle(self, key, app):
        if key == "P":
            app.preview("beep")
            return True
        return super().handle(key, app)


def render(ui, c, app, screen):
    from qmlite.controls import button
    from quartermaster.ui.gfx import TEXT, MUTED, GOLD
    service = app.audio
    c.text((24, 88), "Hackberry internal speaker", ui.title, TEXT)
    lines = ["The internal speaker is a Bluetooth audio module.", "Pair XWF-M18-M28-M38 once; the image then remembers it."]
    for i, line in enumerate(lines):
        c.text((24, 132 + i * 27), line, ui.small, MUTED, width=672)
    for i, line in enumerate(c.wrap(service.status, 668, ui.body)[:3]):
        c.text((24, 212 + i * 31), line, ui.body, GOLD)
    if not service.busy:
        button(ui, c, (24, 332, 232, 389), "Search speakers", lambda: service.search(app))
        button(ui, c, (248, 332, 456, 389), "Check output", lambda: service.refresh(app))
        button(ui, c, (472, 332, 696, 389), "Preview", lambda: app.preview("beep"))
        if service.devices:
            def choose():
                def selected(address):
                    device = next(d for d in service.devices if d["address"] == address)
                    app.confirm("Pair this speaker?", device["name"] + " · " + address,
                                "Pair & connect", lambda: service.connect(app, device))
                app.push(Picker("Choose your speaker", [(d["address"], d["name"], d["address"])
                                                       for d in service.devices], on_select=selected))
            button(ui, c, (24, 410, 696, 469), "Choose speaker to pair & connect", choose)
    button(ui, c, (24, 486, 232, 543), "Alert volume", lambda: volume(app))
    if not service.busy:
        def system_volume():
            app.push(Picker("Speaker output volume", [(v, str(v) + "%", "") for v in (0, 20, 40, 60, 80, 100)],
                            on_select=lambda v: service.job(app, "Setting output volume…", lambda: service.backend.set_volume(v))))
        button(ui, c, (248, 486, 456, 543), "Output volume", system_volume)
        button(ui, c, (472, 486, 696, 543), "Mute / unmute",
               lambda: service.job(app, "Changing output mute…", service.backend.toggle_mute))
    c.text((24, 580), "Volume and mute change only when you select them.", ui.small, MUTED, width=672)


def volume(app):
    from quartermaster.system.config import SETTINGS
    choices = next(choices for key, _, choices, _ in SETTINGS if key == "drive_alert_volume")
    app.push(Picker("Alert volume", [(value, label, "") for value, label in choices],
                    app.cfg.get("drive_alert_volume"), lambda v: app.change("drive_alert_volume", v)))
