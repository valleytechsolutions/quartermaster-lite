"""Use the desktop PipeWire sink without changing system volume or mute."""

import shutil
from types import MethodType
from quartermaster.alerts.tones import PIPEWIRE_AGAIN_SECONDS


def route(player, *, alert=False):
    if not player._pipewire and player._pipewire_off is not None and \
            player.clock() - player._pipewire_off >= PIPEWIRE_AGAIN_SECONDS:
        player._pipewire, player._route_at = True, None
    if not player._pipewire:
        return None
    command = shutil.which("pw-play")
    return (command, 1.0) if command else None


def install(player):
    # All queueing, cancellation, expiry, retry and ALSA fallback remain in Player.
    # The Typix USB DAC does not use the Cardputer's gain compensation or sample curve.
    player.route = MethodType(route, player)
