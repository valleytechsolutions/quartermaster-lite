"""Quartermaster Lite: Quartermaster for the HackberryPi CM5, with a screen layer made for its 720x720 display.

Everything below the screen is the Quartermaster package itself, pinned in vendor/Quartermaster. Lite never edits
it: it draws the same screens at the size of the HackberryPi and turns taps into the keys the CardputerZero uses."""

import sys
from pathlib import Path

__version__ = "0.1.11"
APP_NAME = "Quartermaster Lite"

VENDOR = Path(__file__).resolve().parent.parent / "vendor" / "Quartermaster"


def use_vendored():
    """Put the pinned Quartermaster first on the path, unless an installed copy was put there on purpose."""
    if (VENDOR / "quartermaster" / "__init__.py").is_file() and str(VENDOR) not in sys.path:
        sys.path.insert(0, str(VENDOR))
