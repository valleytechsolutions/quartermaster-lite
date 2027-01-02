"""Quartermaster lifecycle with Lite's native layouts and a shared-screen fallback."""

import os

from PIL import Image

from quartermaster.ui import app as qm_app, icons, screens
from quartermaster.ui.app import App

from qmlite import aircraft_controls, appliance, audio, controls, editing, hackrf_aircraft, hidpi, preferences, utilities
from quartermaster.system.clock_health import ClockHealth
from quartermaster.ui.screens.dialogs import Picker
from qmlite.touch import LiteInput
from qmlite.render import LiteUI
from qmradio import drive as scan_drive
from qmradio.app import ScanApp
from qmrecord.app import RecordApp
from qmhistory.screens import HistoryApp
from qmreport.screens import ReportApp
from qmupdate.page import UpdateApp
import qmlite


def lite_about(about):
    """The About screen says which device and which Lite this is, under Quartermaster's own version."""
    plain = about.About.render
    if getattr(plain, "lite", False):
        return
    from qmlite import __version__
    from quartermaster.ui.gfx import BG, GOLD, MUTED, W, font
    from quartermaster.ui.screens.base import TOP

    def render(self, c, app):
        plain(self, c, app)
        c.rect((126, TOP + 35, W - 4, TOP + 58), fill=BG)
        c.text((126, TOP + 36), "Lite %s" % __version__, font("ui", 9), GOLD)
        c.text((126, TOP + 47), "for the HackberryPi CM5", font("ui", 9), MUTED)
    render.lite = True
    about.About.render = render


class LiteApp(UpdateApp, HistoryApp, ReportApp, RecordApp, ScanApp, App):
    # Only the desktop package updates itself. The dedicated image updates as a whole.
    package = "quartermaster-lite-desktop" if os.environ.get("QMLITE_DESKTOP") == "1" else None
    release = qmlite.__version__

    def __init__(self, *args, lite=None, **kwargs):
        # Quartermaster's screens are laid out on a taller canvas and drawn sharp at the HackberryPi's size.
        hidpi.stretch()
        hidpi.sharp_icons(icons)
        from quartermaster.ui.screens import about
        lite_about(about)
        qm_app.Canvas = hidpi.ScaledCanvas
        self.utilities = utilities.Utilities() if utilities.enabled() else None
        self.lite = lite or LiteUI()
        self.audio = audio.Audio()
        self._audio_busy = False
        scan_drive.install(qm_app)
        super().__init__(*args, **kwargs)
        if self.clock_health is None:
            self.clock_health = ClockHealth()       # the System clock page that Logs leads to needs it
        aircraft_controls.install()
        for key in hackrf_aircraft.SETTINGS:
            self.cfg.setdefault(key, preferences.config.DEFAULTS[key])
        original_drive = self.wardrive_factory

        def make_drive(cfg, gps, **extra):
            options = hackrf_aircraft.drive_options(cfg)
            options.update(extra)
            return original_drive(cfg, gps, **options)

        self.wardrive_factory = make_drive
        if kwargs.get("viewer") is None:
            self.viewer_factory = lambda: hackrf_aircraft.viewer(
                self.root, self.gps, self.cfg, drive=lambda: self.drive if self.wardriving else None,
                diy=bool(self.square))
        if isinstance(self.keyboard, LiteInput):
            self.keyboard.translate = lambda keys: self.lite.translate(keys, self)
        canvas = hidpi.ScaledCanvas()
        self._shade = Image.new("RGBA", canvas.image.size, (0, 0, 0, 170))
        self._region_offered = False
        self._region_busy = False
        self.audio.reconnect(self)

    def change(self, key, value):
        if key in hackrf_aircraft.SETTINGS:
            if self.wardriving or self.sky is not None:
                self.toast("Stop Aircraft and the wardrive before changing receivers.")
                return
            if key == "adsb_source" and value not in ("auto", "hackrf"):
                return
            if key == "adsb_hackrf_serial" and value:
                try:
                    value = hackrf_aircraft.hackrf.serial_number(value)
                except ValueError:
                    return
        if key == "country" and (self.wardriving or self.recon_running or getattr(self, '_region_busy', False)):
            self.toast("Stop collection before changing the radio country.")
            return
        super().change(key, value)
        if key == "country" and self.utilities is not None:
            from qmlite import region
            if region.HELPER.is_file():
                region.apply(self, value)

    def push(self, screen):
        editing.attach(screen)
        return super().push(screen)

    def start_wardrive(self, *args, **kwargs):
        if self._audio_busy:
            self.toast("Speaker setup is finishing. Please wait.")
            return False
        if self._region_busy:
            self.toast("Applying radio country. Please wait.")
            return False
        return super().start_wardrive(*args, **kwargs)

    def stick_yields(self, then):
        if hackrf_aircraft.enabled(self.cfg):
            return False
        return super().stick_yields(then)

    def start_recon(self):
        if self._audio_busy:
            self.toast("Speaker setup is finishing. Please wait.")
            return
        if self._region_busy:
            self.toast("Applying radio country. Please wait.")
            return
        return super().start_recon()

    def save_low(self, level):
        """Use the core's 5% timer and charging guard, then finish the current file."""
        drive = self.drive
        if not self.wardriving or not drive or self.hw.battery is None or self.hw.battery["charging"]:
            return
        if level > qm_app.SAVE_LEVEL:
            return
        # Do not issue file operations on every UI frame if a failing disk raises.
        drive.low_battery = True
        try:
            self.stop_wardrive(show=True, upload=False)
        except Exception:
            from quartermaster.system import faults
            faults.note("Finishing the drive at low battery")
            self.toast("Low battery. Check log before closing.", qm_app.RED, 10)
            return
        if drive.failed:
            self.toast("Low battery. Save failed. Check log.", qm_app.RED, 10)
        elif drive.log_path or getattr(drive, "mesh_path", None) or getattr(drive, "aircraft_path", None):
            self.toast("Battery %d%%. Drive saved and stopped." % level, qm_app.AMBER, 10)
        else:
            self.toast("Battery %d%%. Stopped. No log." % level, qm_app.AMBER, 10)

    def open(self, name):
        if name == "Settings":
            self.home()
            page = appliance.HandheldSettings(utilities=self.utilities is not None, updates=self.updates is not None, packaged=bool(self.package))
            page.items = self.scan_items(page.items)
            self.push(page)
            return
        return super().open(name)

    def booted(self):
        super().booted()
        self.apply_country()

    def shutdown(self):
        self.audio.close()
        return super().shutdown()

    def preview(self, tone):
        super().preview(tone)
        if self.toast_text == "No speaker found":
            self.toast("No audio output. Open Settings → Speakers & audio.", qm_app.AMBER, 7)

    def compose(self):
        if self.utilities is not None and self.utilities.children:
            self.utilities.reap(self)
        if isinstance(self.screen, screens.Splash):
            if self.screen.started is None:
                self.screen.take_over()
                if self.screen.started is None:
                    import time
                    self.screen.started = time.monotonic()
            return self.lite.render(self, None, ())
        if not self._region_offered and isinstance(self.screen, screens.Home) and not self.wardriving and (
                self.utilities is not None or self.scan_problem == ""):
            self._region_offered = True
            if not self.cfg.get("country_set"):
                from quartermaster.system.config import COUNTRIES
                self.push(Picker("Your radio country", [(code, label, "") for code, label in COUNTRIES if code != "01"],
                                 self.suggested_country(), lambda code: self.change("country", code)))
        top = self.screen
        native_modal = isinstance(top, (Picker,) + controls.NATIVE)
        if self.lite.native(top, self) and (not isinstance(top, screens.Modal) or native_modal):
            # Native layouts do not use the shared frame. Preserve App.compose's banner
            # bookkeeping, including the grace interval used by mute/dismiss keys.
            if native_modal:
                under = next(s for s in reversed(self.stack) if not isinstance(s, screens.Modal))
                if isinstance(under, screens.Wardrive) and self.drive is not None:
                    under.notices(self, self.drive.status())
            shown = self.banners()
            if shown:
                self._banners, self._banners_gone, self._banners_on = shown, None, top
            elif self._banners and self._banners_gone is None:
                import time
                self._banners_gone = time.monotonic()
            return self.lite.render(self, None, shown)
        picture = super().compose()
        return self.lite.render(self, picture, self.banners())

    def busy(self, text):
        """A notice right away, before a call that takes a few seconds."""
        self.display.show(self.lite.notice(text))
        self._deaf = True
