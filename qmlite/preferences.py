"""Lite defaults without overwriting saved notification choices or core defaults."""

from pathlib import Path

from quartermaster.alerts import drive_watch, recon
from quartermaster.system import config
from qmlite import hackrf_aircraft

# The core's existing atomic save keeps these Lite settings with its other keys.
config.DEFAULTS.update(adsb_source="auto", adsb_hackrf_serial="")


def load(path=None):
    path = config.PATH if path is None else Path(path)
    cfg = config.load(path)
    # Match the core's backup recovery before deciding a choice is absent.
    saved = config._read(path)
    if saved is False:
        saved = config._read(config._backup(path))
    saved = saved or {}
    cfg.update(adsb_source=hackrf_aircraft.source(saved), adsb_hackrf_serial=hackrf_aircraft.serial(saved))
    for name, values in (("drive_alert_types", drive_watch.TYPES), ("recon_categories", recon.CATEGORIES)):
        if name not in saved:
            cfg[name] = list(values)
    return cfg
