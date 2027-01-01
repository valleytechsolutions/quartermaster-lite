"""A wardrive and a Recon session that scan without gaps.

Quartermaster's own engine keeps doing everything else: GPS placement, filters, alerts, logs and recovery. Where the
scan service is missing or refuses this user, the engine scans the way it always did and the screen says why.
"""

from functools import partial
from pathlib import Path

from quartermaster.modes import engine, recon_engine
from quartermaster.radio.ble import BleScanner
from quartermaster.radio.deepscan import DeepScan
from quartermaster.radio.wifi import capabilities, channel_of, band_of, security_label
from quartermaster.system import faults, hardware, radio_choices

from qmradio import country, nl80211
from qmradio.bluetooth import TurboBluetooth
from qmradio.client import Client
from qmradio.fleet import TurboFleet

SYS_BT = Path("/sys/class/bluetooth")
MONITOR = "803"               # /sys/class/net/<name>/type of an interface that only listens and cannot scan


class SpareDeepScan(DeepScan):
    """Deep scan with spare USB adapters only. One that listens no longer scans, and hears far fewer access points.

    The built-in radio is slow and often carries this device's own connection, so it never counts as cover for a USB
    adapter: every band that a USB adapter brings is still scanned by one. That also holds for the settings that
    would make every USB adapter listen."""

    def __init__(self, cfg, *args, **kwargs):
        cfg = dict(cfg)
        if cfg.get("deep_scan") == "debug":
            cfg.update(deep_scan=True, deep_scan_adapter="auto")
        if cfg.get("deep_scan_all") == "usb":
            cfg["deep_scan_all"] = "auto"
        super().__init__(cfg, *args, **kwargs)

    @staticmethod
    def _without_cover(adapters):
        return [a if a.get("external") else dict(a, bands=[]) for a in adapters]

    @staticmethod
    def _whole(found, adapters):
        bands = {a["interface"]: a.get("bands", []) for a in adapters}
        return [a if a.get("external") else dict(a, bands=bands.get(a["interface"], [])) for a in found]

    def plan_roles(self, adapters, nodes=()):
        return self._whole(super().plan_roles(self._without_cover(adapters), nodes), adapters)

    def follow(self, adapters, *args, **kwargs):
        return self._whole(super().follow(self._without_cover(adapters), *args, **kwargs), adapters)


def finish(net):
    """The same words for a network's channel and security as every other part of Quartermaster uses."""
    net["channel"], net["band"] = channel_of(net["frequency"]), band_of(net["frequency"])
    net["capabilities"] = capabilities(net)
    net["security"] = security_label(net)
    return net


def shares_wifi(name, sys_bt=SYS_BT):
    """Whether this Bluetooth controller sits in the same chip as a Wi-Fi radio, and so shares its aerial."""
    try:
        device = (Path(sys_bt) / name / "device").resolve()
    except OSError:
        return False
    for place in (device, *list(device.parents)[:2]):
        try:
            if any(place.glob("net/wl*")) or any(place.glob("*/net/wl*")):
                return True
        except OSError:
            pass
    return False


def controllers(cfg):
    """The hci names to listen with, the one for Bluetooth LE first: a stick of its own before one that shares."""
    assignments = radio_choices.bluetooth_options(cfg)
    radios = hardware.bluetooth_adapters()
    names = radio_choices.bluetooth_names(radios, cfg.get("ble_source", "auto"), assignments)
    mine = [r for r in radios if r["name"] in names]
    mine.sort(key=lambda r: (r["external"] and shares_wifi(r["name"]), not r["external"], r["name"]))
    return [r["name"] for r in mine]


class Turbo:
    """Mixed into the engine's Wardrive and Recon."""

    turbo = False
    turbo_reason = ""
    connect = staticmethod(Client)
    _older = {}

    def start(self):
        if self.state != "running":
            self._prepare()
        return super().start()

    def _prepare(self):
        self.turbo, self.turbo_reason = False, ""
        if getattr(self, "lora_only", False):
            return
        if self._engine_ble:
            self._own_ble, self.ble = True, None        # An earlier run may have left its own, closed by now.
        self.cfg.update(self._older)
        self._older = {}
        self.deep_class = self._engine_deep
        try:
            client = self.connect()
        except OSError as exc:
            self.turbo_reason = exc.strerror or str(exc)
            self.fleet_class = self._engine_fleet
            return
        keeper = country.Keeper(self.cfg)
        try:
            link = nl80211.Netlink()
            try:
                keeper.start(client, link)
            finally:
                link.close()
        except OSError:
            faults.note("Setting the Wi-Fi country")
        hardware.forget_radios()
        self.turbo = True
        # These two belong to the older scanner. The new one already does what they were for.
        self._older = {key: self.cfg[key] for key in ("direct_scan", "radio_tuning") if key in self.cfg}
        self.cfg.update(direct_scan=False, radio_tuning=False)
        if self._engine_deep is DeepScan:
            self.deep_class = SpareDeepScan
        bands = engine.BANDS.get(self.cfg.get("wifi_bands", "all"))
        self.fleet_class = partial(TurboFleet, client=client, connect=self.connect, bands=bands, finish=finish,
                                   keeper=keeper, speed=lambda: self.gps.snapshot().get("speed"))
        if self.cfg.get("ble", True) and self._engine_ble:
            active = lambda: not self._stop.is_set()  # noqa: E731
            self._own_ble = False
            self.ble = TurboBluetooth(self.connect, partial(controllers, self.cfg), active=active,
                                      fallback=partial(self._older_ble, active))

    def _older_ble(self, active):
        args = {"active": active}
        if self.cfg.get("ble_source", "auto") != "auto":
            args["source"] = self.cfg["ble_source"]
        assignments = radio_choices.bluetooth_options(self.cfg)
        if assignments:
            args["assignments"] = assignments
        return BleScanner(**args)

    def _priority_roles(self, adapters):
        if not self.turbo:
            return super()._priority_roles(adapters)
        # One pool for all radios: nothing to divide, reserve or hand over. A band chosen for one radio stays its own.
        return [dict({k: v for k, v in a.items() if k != "scan_selection"}, turbo_bands=a["scan_selection"])
                if "scan_selection" in a else a for a in adapters if a.get("type") != MONITOR]

    def survey(self):
        """The live channel picture, or None while the older scanner works."""
        fleet = self.fleet
        if not self.turbo or not hasattr(fleet, "survey"):
            return None
        found = fleet.survey()
        if hasattr(self.ble, "survey"):
            found["bluetooth"] = self.ble.survey()
        return found


class Wardrive(Turbo, engine.Wardrive):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._engine_fleet, self._engine_ble = self.fleet_class, self._own_ble
        self._engine_deep = self.deep_class


class Recon(Turbo, recon_engine.Recon):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._engine_fleet, self._engine_ble = self.fleet_class, self._own_ble
        self._engine_deep = self.deep_class


def install(app_module):
    """Quartermaster's app makes its drives from these from now on."""
    app_module.Wardrive, app_module.Recon = Wardrive, Recon


def set_country(cfg, connect=Client):
    """Give Linux the country now. (what Linux applies, whether it was a guess, "" or why not)."""
    wanted, guess = country.wanted(cfg)
    try:
        client = connect()
    except OSError as exc:
        return "", guess, exc.strerror or str(exc)
    link = None
    try:
        link = nl80211.Netlink()
        now = country.apply(client, link, cfg)
    except OSError as exc:
        return "", guess, exc.strerror or str(exc)
    finally:
        client.close()
        if link is not None:
            link.close()
    hardware.forget_radios()
    return now, guess, ""
