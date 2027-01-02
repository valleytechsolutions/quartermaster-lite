"""Quartermaster for the standard TypixDeck. Shares the pinned collection core."""

__version__ = "0.1.11"


import sys
from pathlib import Path

VENDOR = Path(__file__).resolve().parent.parent / "vendor/Quartermaster-Typix"


def use_vendored():
    if not (VENDOR / "quartermaster/__init__.py").is_file():
        raise RuntimeError("Typix core missing. Run git submodule update --init --recursive.")
    if str(VENDOR) not in sys.path:
        sys.path.insert(0, str(VENDOR))
