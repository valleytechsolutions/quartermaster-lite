"""Quartermaster's App, unchanged but for how a frame is put together: the CardputerZero picture is made as always
(so every screen keeps its state, banners and toasts exactly as Quartermaster keeps them), then LiteUI draws the
720x720 frame from it."""

from quartermaster.ui import screens
from quartermaster.ui.app import App

from qmlite.render import LiteUI


class LiteApp(App):
    def __init__(self, *args, lite=None, **kwargs):
        self.lite = lite or LiteUI()
        super().__init__(*args, **kwargs)

    def compose(self):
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
