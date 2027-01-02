"""Typix presentation around the unmodified, pinned Quartermaster lifecycle."""

from PIL import Image
from qmlite import editing, hidpi
from qmlite.touch import LiteInput
from quartermaster.ui import app as core, icons, screens
from quartermaster.system.clock_health import ClockHealth
from quartermaster.ui.screens.dialogs import Picker
from qtypix.render import Standby, TypixUI
from qtypix.settings import TypixSettings
from qmradio import drive as scan_drive
from qmradio.app import ScanApp
from qmrecord.app import RecordApp
from qmhistory.screens import HistoryApp
from qmreport.screens import ReportApp
from qmupdate.page import UpdateApp
import qtypix


class TypixApp(UpdateApp, HistoryApp, ReportApp, RecordApp, ScanApp, core.App):
    package, release = "quartermaster-typix", qtypix.__version__

    def __init__(self, *args, shortcuts, ui=None, **kwargs):
        hidpi.stretch(height=294)
        hidpi.sharp_icons(icons)
        core.Canvas = hidpi.ScaledCanvas
        self.lite = ui or TypixUI()
        self.shortcuts = shortcuts
        self.utilities = None
        scan_drive.install(core)
        super().__init__(*args, **kwargs)
        if self.clock_health is None:
            self.clock_health = ClockHealth()       # the System clock page that Logs leads to needs it
        from qtypix.audio import install
        install(self.player)
        self._shade = Image.new("RGBA", hidpi.ScaledCanvas().image.size, (0, 0, 0, 170))
        if isinstance(self.keyboard, LiteInput):
            self.keyboard.translate = lambda keys: self.lite.translate(keys, self)

    def push(self, screen):
        editing.attach(screen)
        return super().push(screen)

    def navigate(self, name):
        if self.flashing():
            self.toast("Wait for the current firmware operation to finish.")
            return
        if name == "Home":
            return self.home()
        return self.open(name)

    def open(self, name):
        if name == "Wardrive" and not self.wardriving:
            self.home()
            self.push(Standby())
        elif name == "Settings":
            self.home()
            self.push(TypixSettings(self))
        else:
            return super().open(name)

    def change(self, key, value):
        if key == "country" and (self.wardriving or self.recon_running):
            self.toast("Stop collecting before changing the radio country.")
            return
        super().change(key, value)

    def compose(self):
        screen = self.screen
        if self.lite.native(screen, self):
            # Keep the core's notification lifecycle even when it has no pixels to draw.
            if isinstance(screen, screens.Modal):
                under = next(s for s in reversed(self.stack) if not isinstance(s, screens.Modal))
                if isinstance(under, screens.Wardrive) and self.drive is not None:
                    under.notices(self, self.drive.status())
            shown = self.banners()
            if shown:
                self._banners, self._banners_gone, self._banners_on = shown, None, screen
            elif self._banners and self._banners_gone is None:
                import time
                self._banners_gone = time.monotonic()
            return self.lite.render(self, None, shown)
        picture = super().compose()
        return self.lite.render(self, picture, self.banners())

    def busy(self, text):
        picture = self.lite.saving(text) if getattr(self, "_saving_wardrive", False) else self.lite.notice(text)
        self.display.show(picture)
        self._deaf = True

    def stop_wardrive(self, *args, **kwargs):
        # The existing SDL owner animates only the small compass inset while
        # the original save completes. No worker, timer or delay owns the save.
        self._saving_wardrive = True
        try:
            return super().stop_wardrive(*args, **kwargs)
        finally:
            self._saving_wardrive = False
            self.dirty = True

    def booted(self):
        super().booted()
        # Linux keeps 6 GHz off until it knows the country. Until one is chosen the time zone answers, and the picker
        # starts on that answer, so nothing is decided without being shown.
        self.apply_country()
        if not self.cfg.get("country_set") and not self.wardriving:
            from quartermaster.system.config import COUNTRIES
            self.push(Picker("Your radio country", [(key, label, "") for key, label in COUNTRIES if key != "01"],
                             self.suggested_country(), lambda value: self.change("country", value)))
