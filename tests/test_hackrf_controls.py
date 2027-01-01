"""Handheld settings and hardware readiness for the explicit HackRF receiver."""

from types import SimpleNamespace

from qmlite import aircraft_controls, hackrf, hackrf_aircraft, preferences
from qmlite.appliance import HandheldSettings
from quartermaster.system import config
from quartermaster.ui.keys import Key

from test_handheld import panel as handheld_panel

panel = handheld_panel

SERIAL = "0123456789abcdef0123456789abcdef"
DEVICE = dict(kind="hackrf", serial=SERIAL, port="1-2", label="HackRF")


def test_auto_aircraft_uses_current_core_device_identity_contract(monkeypatch):
    from quartermaster.modes.engine import Wardrive

    found = [dict(DEVICE)]
    monkeypatch.setattr(hackrf_aircraft, "LINUX", True)
    monkeypatch.setattr(hackrf, "devices", lambda: list(found))
    cfg = dict(adsb="auto", adsb_source="hackrf", adsb_hackrf_serial=SERIAL)
    options = hackrf_aircraft.drive_options(cfg)
    drive = SimpleNamespace(cfg=cfg, sdr=options["sdr"])
    assert Wardrive._sky_wanted(drive)
    found[0]["serial"] = "f" * 32
    assert not Wardrive._sky_wanted(drive)
    found.clear()
    assert not Wardrive._sky_wanted(drive)


def test_lite_selection_round_trip_uses_existing_atomic_profile_save(tmp_path):
    path = tmp_path / "config.json"
    cfg = preferences.load(path)
    assert cfg["adsb_source"] == "auto" and cfg["adsb_hackrf_serial"] == ""
    cfg.update(adsb_source="hackrf", adsb_hackrf_serial=SERIAL.upper())
    config.save(cfg, path)
    loaded = preferences.load(path)
    assert loaded["adsb_source"] == "hackrf" and loaded["adsb_hackrf_serial"] == SERIAL
    path.write_text('{"adsb_source":"unknown","adsb_hackrf_serial":"-d"}')
    assert preferences.load(path)["adsb_source"] == "auto"
    assert preferences.load(path)["adsb_hackrf_serial"] == ""


def test_hackrf_settings_keep_missing_choice_and_lock_during_viewing(panel, monkeypatch):
    monkeypatch.setattr(hackrf_aircraft, "LINUX", True)
    monkeypatch.setattr(hackrf, "devices", lambda: [DEVICE])
    panel.cfg.update(adsb_source="hackrf", adsb_hackrf_serial="f" * 32)
    panel.open("Settings")
    settings = panel.screen
    assert isinstance(settings, HandheldSettings)
    settings.index = next(i for i, row in enumerate(settings.items) if row[0] == "adsb_hackrf_serial")
    settings.handle(Key("ENTER"), panel)
    picker = panel.screen
    assert any(row[0] == "f" * 32 and row[1] == "Not connected" for row in picker.options)
    panel.pop()
    panel.sky = SimpleNamespace(stop=lambda: "")
    try:
        assert settings.locked(panel, "adsb_source") == "the aircraft viewer"
        panel.change("adsb_source", "auto")
        assert panel.cfg["adsb_source"] == "hackrf"
    finally:
        panel.sky = None


def test_readiness_uses_hackrf_identity_without_opening_radio_or_requiring_rtl(panel, monkeypatch):
    monkeypatch.setattr(hackrf_aircraft, "LINUX", True)
    monkeypatch.setattr(hackrf, "devices", lambda: [DEVICE])
    monkeypatch.setattr(hackrf_aircraft, "find_tools", lambda: hackrf.Tools("transfer", "decoder"))

    def forbidden(*args, **kwargs):
        raise AssertionError("Readiness must not start helpers or probe USB")

    monkeypatch.setattr(hackrf, "probe", forbidden)
    monkeypatch.setattr(hackrf, "Transport", forbidden)
    panel.cfg.update(adsb_source="hackrf", adsb_hackrf_serial=SERIAL)
    panel.hw.sdr, panel.hw.decoder = [], ""
    assert aircraft_controls.sky_ready(panel)[0]
    card = aircraft_controls.aircraft_card(panel, None)
    assert "HackRF" in card["title"] and "2.4 MS/s" in card["detail"]
    stopped = []
    panel.sticks = SimpleNamespace(holder="listen", stop=lambda _: stopped.append(1))
    assert panel.stick_yields(lambda: None) is False and not stopped
    panel.sticks = None
    panel.cfg["adsb_hackrf_serial"] = "f" * 32
    assert not aircraft_controls.sky_ready(panel)[0]


def test_settings_offer_only_the_receivers_lite_can_start():
    rows = [row[0] for row in HandheldSettings().items]
    assert rows.count("adsb_source") == rows.count("adsb_hackrf_serial") == 1
    assert "adsb_adsbee_serial" not in rows
