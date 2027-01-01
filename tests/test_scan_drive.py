"""A drive uses the new scanner when the service is there, and the one it always had when it is not."""

import errno
from types import SimpleNamespace

import pytest

from qmradio import drive
from qmradio.bluetooth import TurboBluetooth
from qmradio.client import Unavailable
from qmradio.fleet import TurboFleet
from quartermaster.modes import engine, recon_engine

MISSING = "The scan service is not installed."


def missing():
    raise Unavailable(errno.ENOENT, MISSING)


@pytest.fixture
def linux(monkeypatch):
    """No netlink, no country and no real adapters. Returns what was asked and closed."""
    log = []
    monkeypatch.setattr(drive.nl80211, "Netlink", lambda: SimpleNamespace(close=lambda: log.append("link closed")))
    monkeypatch.setattr(drive.country, "apply", lambda client, link, cfg: log.append("country") or "DE")
    monkeypatch.setattr(drive.hardware, "forget_radios", lambda: log.append("forget"))
    return log


@pytest.fixture(params=["Wardrive", "Recon"])
def make(request, tmp_path, monkeypatch):
    older = {"Wardrive": engine.Wardrive, "Recon": recon_engine.Recon}[request.param]
    monkeypatch.setattr(older, "start", lambda self: "started")

    def build(connect, cfg=None, **extra):
        found = getattr(drive, request.param)(cfg or {}, SimpleNamespace(snapshot=dict), root=tmp_path, adapters=[],
                                              wifi_names=SimpleNamespace(), **extra)
        found.connect = connect
        return found
    return build


def test_without_the_service_the_older_fleet_scans(make, linux):
    older = object()
    mine = make(missing, fleet=older)
    assert mine.start() == "started"
    assert not mine.turbo and mine.turbo_reason == MISSING
    assert mine.fleet_class is older and mine.ble is None and mine._own_ble and linux == []
    assert mine.survey() is None


def test_with_the_service_the_turbo_classes_are_used(make, linux):
    client = SimpleNamespace(alive=True)
    mine = make(lambda: client, {"wifi_bands": "all"})
    mine.start()
    assert mine.turbo and mine.turbo_reason == "" and linux == ["country", "link closed", "forget"]
    fleet = mine.fleet_class([], None, 0.0)
    assert isinstance(fleet, TurboFleet) and fleet.client is client and fleet.finish is drive.finish
    mine.gps = SimpleNamespace(snapshot=lambda: {"valid": True, "speed": 12.5})
    assert fleet.speed() == 12.5
    assert isinstance(mine.ble, TurboBluetooth) and not mine._own_ble and callable(mine.ble.fallback)
    mine.fleet = fleet
    found = mine.survey()
    assert found["bands"] == {} and found["bluetooth"]["mode"] == "direct"


def test_bluetooth_switched_off_or_brought_along_is_left_alone(make, linux):
    mine = make(lambda: None, {"ble": False})
    mine.start()
    assert mine.turbo and mine.ble is None
    own = object()
    mine = make(lambda: None, ble=own)
    mine.start()
    assert mine.ble is own


def test_a_country_that_cannot_be_set_does_not_stop_the_drive(make, linux, monkeypatch):
    def refuse(*a):
        raise OSError(errno.EPERM, "no")
    monkeypatch.setattr(drive.country, "apply", refuse)
    mine = make(lambda: None)
    mine.start()
    assert mine.turbo and "link closed" in linux


def test_a_running_drive_is_not_prepared_again(make):
    mine = make(lambda: pytest.fail("connected again"))
    mine.state = "running"
    mine.start()


def test_bluetooth_goes_on_when_the_service_is_gone_at_the_next_start(make, linux):
    mine = make(lambda: None)
    mine.start()
    mine.connect = missing
    mine.start()
    assert not mine.turbo and (mine._own_ble or not isinstance(mine.ble, TurboBluetooth))


def test_one_pool_keeps_the_band_chosen_for_a_radio(make, linux):
    mine = make(lambda: None)
    mine.start()
    assert mine._priority_roles([{"interface": "a"}, {"interface": "b", "scan_selection": ["5"]}]) == [
        {"interface": "a"}, {"interface": "b", "turbo_bands": ["5"]}]


def test_a_lora_drive_needs_no_service(tmp_path, monkeypatch):
    monkeypatch.setattr(engine.Wardrive, "start", lambda self: None)
    mine = drive.Wardrive({}, SimpleNamespace(), root=tmp_path, adapters=[], wifi_names=SimpleNamespace(), lora_only=True)
    mine.connect = lambda: pytest.fail("the service was asked")
    mine.start()
    assert not mine.turbo and mine.turbo_reason == ""


def test_install_puts_them_into_the_app():
    app = SimpleNamespace(Wardrive=engine.Wardrive, Recon=recon_engine.Recon)
    drive.install(app)
    assert app.Wardrive is drive.Wardrive and app.Recon is drive.Recon
    assert issubclass(app.Wardrive, engine.Wardrive) and issubclass(app.Recon, recon_engine.Recon)


def test_a_network_gets_the_usual_words():
    net = drive.finish({"frequency": 5955, "ssid": "", "privacy": False, "ibss": False, "wps": False, "wpa": None,
                        "rsn": {"pairwise": ["CCMP"], "auth": ["SAE"]}})
    assert net["channel"] == 1 and net["band"] == "6" and "SAE" in net["capabilities"] and net["security"]


def test_a_bluetooth_stick_of_its_own_comes_first(tmp_path, monkeypatch):
    for name, place in (("hci0", "inside"), ("hci1", "both/1.0"), ("hci2", "stick/1.0")):
        (tmp_path / place).mkdir(parents=True)
        (tmp_path / "bt" / name).mkdir(parents=True)
        (tmp_path / "bt" / name / "device").symlink_to(tmp_path / place)
    (tmp_path / "both" / "1.2" / "net" / "wlan1").mkdir(parents=True)
    assert [drive.shares_wifi(n, tmp_path / "bt") for n in ("hci0", "hci1", "hci2")] == [False, True, False]
    radios = [{"name": "hci0", "external": False}, {"name": "hci1", "external": True}, {"name": "hci2", "external": True}]
    monkeypatch.setattr(drive.hardware, "bluetooth_adapters", lambda: radios)
    monkeypatch.setattr(drive.radio_choices, "bluetooth_options", lambda cfg: {})
    monkeypatch.setattr(drive.radio_choices, "bluetooth_names", lambda *a: ["hci0", "hci1", "hci2"])
    monkeypatch.setattr(drive, "shares_wifi", lambda name: name == "hci1")
    assert drive.controllers({}) == ["hci2", "hci0", "hci1"]


def test_set_country_says_what_linux_did_or_why_not(linux):
    cfg = {"country": "DE", "country_set": True}
    assert drive.set_country(cfg, missing) == ("", False, MISSING)
    client = SimpleNamespace(close=lambda: linux.append("client closed"))
    assert drive.set_country(cfg, lambda: client) == ("DE", False, "")
    assert linux == ["country", "client closed", "link closed", "forget"]


BUILTIN = {"interface": "wlan0", "phy": "phy0", "driver": "brcmfmac", "external": False, "bands": ["2.4", "5"], "monitor": False,
           "type": "1"}
ALFA = {"interface": "wlan1", "phy": "phy1", "driver": "mt7921u", "external": True, "bands": ["2.4", "5", "6"], "monitor": True,
        "type": "1"}
SECOND = dict(ALFA, interface="wlan2", phy="phy2")
DUAL = dict(ALFA, interface="wlan3", phy="phy3", bands=["2.4", "5"])
LISTEN = [{"deep_scan": True}, {"deep_scan": True, "deep_scan_all": "usb"}, {"deep_scan": "debug"},
          {"deep_scan": True, "deep_scan_adapter": "wlan1"}, {"deep_scan": "debug", "deep_scan_all": "usb"},
          {"deep_scan": True, "deep_scan_all": "usb", "deep_scan_adapter": "wlan1"}]


def planned(deep_class, cfg, adapters):
    """(adapters that scan, adapters that only listen)"""
    def request(cmd, **_):
        assert cmd == "adapters"
        return {"adapters": [dict(interface=a["interface"], monitor=a["monitor"], freqs=[2412, 5180, 5955])
                             for a in adapters if a["external"]]}
    deep = deep_class(dict(cfg), connect=lambda: (SimpleNamespace(request=request), "ready", ""))
    assert deep.open()
    scan = deep.plan_roles([dict(a) for a in adapters])
    return scan, [a["interface"] for a in deep.roles["monitors"]]


@pytest.mark.parametrize("cfg", LISTEN)
@pytest.mark.parametrize("usb", [ALFA, DUAL])
def test_deep_scan_never_takes_the_only_usb_radio(cfg, usb):
    scan, listen = planned(drive.SpareDeepScan, cfg, [BUILTIN, usb])
    assert scan == [BUILTIN, usb] and listen == []


def test_the_setting_that_took_it_before():
    """All USB and Debug made the only tri-band radio listen, and left the built-in one to scan alone."""
    for cfg in LISTEN[1:3]:
        scan, listen = planned(drive.DeepScan, cfg, [BUILTIN, ALFA])
        assert [a["interface"] for a in scan] == ["wlan0"] and listen == ["wlan1"]


@pytest.mark.parametrize("cfg", LISTEN[:3])
def test_deep_scan_uses_a_spare_radio(cfg):
    scan, listen = planned(drive.SpareDeepScan, cfg, [BUILTIN, ALFA, SECOND])
    assert scan[0] == BUILTIN and len(scan) == 2 and len(listen) == 1
    scan, listen = planned(drive.SpareDeepScan, cfg, [BUILTIN, ALFA, DUAL])
    assert scan == [BUILTIN, ALFA] and listen == ["wlan3"]


def test_following_keeps_what_the_built_in_radio_can_do():
    deep = drive.SpareDeepScan({"deep_scan": True})
    deep.tune = lambda adapters: None
    assert deep.follow([BUILTIN, ALFA]) == [BUILTIN, ALFA]


def test_the_drive_uses_it_only_with_the_new_scanner(make, linux):
    mine = make(lambda: None, {"ble": False})
    mine.start()
    assert mine.deep_class is drive.SpareDeepScan
    mine.connect = missing
    mine.start()
    assert mine.deep_class is drive.DeepScan


def test_an_interface_that_only_listens_is_not_given_to_the_scanner(make, linux):
    mine = make(lambda: None, {"ble": False})
    mine.start()
    assert mine._priority_roles([BUILTIN, dict(ALFA, interface="qmmon0", type="803")]) == [BUILTIN]
