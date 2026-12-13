"""Quartermaster's App, unchanged but for how a frame is put together: the CardputerZero picture is made as always
(so every screen keeps its state, banners and toasts exactly as Quartermaster keeps them), then LiteUI draws the
720x720 frame from it."""

from PIL import Image

from quartermaster.ui import app as qm_app, icons, screens
from quartermaster.ui.app import App

from qmlite import appliance, hidpi, utilities
from qmlite.touch import LiteInput
from qmlite.render import LiteUI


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


class LiteApp(App):
    def __init__(self, *args, lite=None, **kwargs):
        # Quartermaster's screens are laid out on a taller canvas and drawn sharp at the HackberryPi's size.
        hidpi.stretch()
        hidpi.sharp_icons(icons)
        from quartermaster.ui.screens import about
        lite_about(about)
        qm_app.Canvas = hidpi.ScaledCanvas
        self.utilities = utilities.Utilities() if utilities.enabled() else None
        self.lite = lite or LiteUI()
        super().__init__(*args, **kwargs)
        if isinstance(self.keyboard, LiteInput):
            self.keyboard.translate = lambda keys: self.lite.translate(keys, self)
        canvas = hidpi.ScaledCanvas()
        self._shade = Image.new("RGBA", canvas.image.size, (0, 0, 0, 170))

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
        if self.utilities is not None and name == "Settings":
            self.home()
            self.push(appliance.HandheldSettings(diy=bool(self.square), updates=self.updates is not None))
            return
        return super().open(name)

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
        picture = super().compose()
        return self.lite.render(self, picture, self.banners())

    def busy(self, text):
        """A notice right away, before a call that takes a few seconds."""
        self.display.show(self.lite.notice(text))
        self._deaf = True
