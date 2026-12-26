"""Use the desktop PipeWire sink without changing system volume or mute."""

import errno
import os
import shutil
import subprocess
import threading
import wave
from pathlib import Path
from types import MethodType
from quartermaster.alerts.tones import PIPEWIRE_AGAIN_SECONDS

RATE, CHANNELS = 48000, 2
CONVERT_TIMEOUT = 5.0


def native_wav(source, run=subprocess.run):
    """Cache the chosen tone in the Typix USB DAC's native format, without gain changes.

    Called only by Player's audio/preparation workers, before its final expiry
    and cancellation checks. The original WAV and user's sound library stay intact.
    """
    source = Path(source)
    with wave.open(str(source), "rb") as wav:
        rate, channels, width, frames = wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes()
    if (rate, channels, width) == (RATE, CHANNELS, 2):
        return source
    if channels not in (1, 2) or width != 2 or not frames:
        raise ValueError("Unsupported prepared alert WAV")
    stamp = source.stat()
    target = source.parent / "typix-48000-stereo-v1" / (
        "%s-%x-%x.wav" % (source.stem, stamp.st_size, stamp.st_mtime_ns))
    if target.is_file():
        return target
    converter = shutil.which("ffmpeg")
    if converter is None:
        raise OSError(errno.EIO, "Typix alert conversion requires ffmpeg")
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = target.with_name(".%s.%d.%d" % (target.name, os.getpid(), threading.get_ident()))
    argv = [converter, "-nostdin", "-hide_banner", "-loglevel", "error", "-threads", "1",
            "-filter_threads", "1", "-i", str(source), "-map", "0:a:0", "-vn", "-sn", "-dn"]
    if channels == 1:
        argv += ["-af", "pan=stereo|c0=c0|c1=c0"]  # Same level in each speaker, no downmix attenuation.
    argv += ["-ar", str(RATE), "-ac", str(CHANNELS), "-c:a", "pcm_s16le", "-f", "wav", "-y", str(temporary)]
    try:
        try:
            run(argv, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True, timeout=CONVERT_TIMEOUT)
        except subprocess.TimeoutExpired as exc:
            raise OSError(errno.EAGAIN, "Typix alert conversion timed out") from exc
        except subprocess.CalledProcessError as exc:
            raise OSError(errno.EIO, "Typix alert conversion failed") from exc
        with wave.open(str(temporary), "rb") as wav:
            if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (RATE, CHANNELS, 2) or \
                    abs(wav.getnframes() / RATE - frames / rate) > 2 / RATE:
                raise ValueError("Converted alert format or duration changed unexpectedly")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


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
    if getattr(player, "_typix_native_audio", False):
        return
    original_path = player.path

    def path(_player, tone, volume, plain=False):
        return native_wav(original_path(tone, volume, plain=plain))

    player.path = MethodType(path, player)
    player._typix_native_audio = True
