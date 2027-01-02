"""Alert tones of this package, added to Quartermaster's own list so every alert can use them."""

from pathlib import Path

from quartermaster.alerts import tones

RANGERS = "rangers"
FILE = Path(__file__).resolve().parent / "assets" / "rangers.wav"
_core_render = tones.render


def render(tone, volume="high", *, cardputer=False, plain=False, **options):
    """tones.render with Rangers added, at the same levels as the other tones."""
    if tone != RANGERS:
        return _core_render(tone, volume, cardputer=cardputer, plain=plain, **options)
    levels = tones.CARDPUTER_VOLUMES if cardputer else tones.PLAIN_VOLUMES if plain else tones.VOLUMES
    return (tones.read_wav(FILE) * 32767 * levels.get(volume, levels["high"])).astype("<i2")


def install():
    """Before the settings are loaded, so that a saved choice is known. Once."""
    if RANGERS in tones.ORDER:
        return
    tones.TONES[RANGERS] = ("Rangers", [])
    tones.ORDER = tones.ORDER[:-1] + (RANGERS,) + tones.ORDER[-1:]      # Silent stays last
    tones.render = render
