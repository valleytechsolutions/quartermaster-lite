"""HackRF readiness in Lite's existing Hardware and Radio screens."""

from quartermaster.aircraft import adsb
from quartermaster.ui import radio_screens, screens
from quartermaster.ui.gfx import AMBER, GOLD, GREEN, MUTED
from quartermaster.ui.screens import hardware

from . import hackrf_aircraft

_ready = hardware.sky_ready
_card = hardware.Hardware.aircraft_card
_stick = radio_screens.stick


def sky_ready(app):
    if not hackrf_aircraft.enabled(app.cfg):
        return _ready(app)
    if app.wardriving:
        live = app.drive.aircraft
        if live is None:
            return False, "This wardrive does not listen for aircraft"
        state = live.status()
        return state["state"] == adsb.RUNNING, state["detail"]
    try:
        hackrf_aircraft.hackrf.select_device(hackrf_aircraft.hackrf.devices(), hackrf_aircraft.serial(app.cfg))
    except (hackrf_aircraft.hackrf.Unavailable, ValueError) as exc:
        return False, str(exc)
    if hackrf_aircraft.find_tools() is None:
        return False, "Install hackrf and dump1090-fa for HackRF aircraft reception"
    return True, "HackRF ready (experimental 2.4 MS/s)"


def aircraft_card(app, status):
    if not hackrf_aircraft.enabled(app.cfg):
        return _card(app, status)
    live = status.get("adsb") if status is not None else None
    ready, words = sky_ready(app)
    if live is not None:
        words = live["detail"]
    if app.cfg.get("adsb") is False:
        words = "Aircraft logging is off. Open Aircraft for a viewing session."
    color = GREEN if live and live["state"] == adsb.RUNNING else GOLD if ready else AMBER
    return {"tag": "SDR", "title": "Radio for aircraft (HackRF)", "color": color, "detail_color": color,
            "detail": words, "right": "Aircraft" if ready else ""}


def stick(app):
    if not hackrf_aircraft.enabled(app.cfg):
        return _stick(app)
    live = app.drive.aircraft if app.wardriving else app.sky
    if live is not None:
        state = live.status()
        if state["state"] == adsb.RUNNING:
            return "%d heard" % state["aircraft"], GREEN
        return ("No HackRF", MUTED) if state["state"] == adsb.NO_DONGLE else ("Unavailable", AMBER)
    ready, _ = sky_ready(app)
    return ("HackRF ready", GOLD) if ready else ("HackRF unavailable", AMBER)


def install():
    """Only memory-level extension points; the pinned core stays unchanged."""
    hardware.sky_ready = screens.sky_ready = radio_screens.sky_ready = sky_ready
    hardware.Hardware.aircraft_card = staticmethod(aircraft_card)
    radio_screens.stick = stick
