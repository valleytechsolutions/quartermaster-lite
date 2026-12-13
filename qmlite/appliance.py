"""Handheld-only system shortcuts inside Lite Settings."""

from quartermaster.ui.screens.settings import Settings

from qmlite.utilities import TOOLS


class HandheldSettings(Settings):
    """Keep stock Settings intact outside of the dedicated session."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.items[:0] = [(None, "HACKBERRY CM5", None, "")] + [
            (key, label, None, "Open %s. Close its window to return here." % label)
            for key, (label, _) in TOOLS.items()
        ]

    @staticmethod
    def value(app, key):
        return "Open" if key in TOOLS else Settings.value(app, key)

    def handle(self, key, app):
        name = self.items[self.index][0]
        if name in TOOLS and key.name in ("ENTER", "SPACE", "LEFT", "RIGHT"):
            if not key.repeat and key.name not in ("LEFT", "RIGHT"):
                app.utilities.launch(name, app)
            return True
        return super().handle(key, app)
