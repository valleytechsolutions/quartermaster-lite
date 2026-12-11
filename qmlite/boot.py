"""The boot animation of Quartermaster Desktop, drawn with Pillow: a radar sweep locks on to the three marks one by
one, gathers them into a row, then the name types itself out under the scope.

The beam, the glow and the marks are made once ahead of time, so a frame is only pastes and a few lines."""

from functools import lru_cache
import math
from pathlib import Path
import threading
import time

from PIL import Image, ImageDraw

from qmlite import __version__
from quartermaster.ui.gfx import BG, FAINT, GOLD, TEXT, font, image

ASSETS = Path(__file__).resolve().parent / "assets"
SECONDS = 3.6
HOLD = 0.6
FRAME = 1 / 30
SIZE = 720
CENTER = (SIZE / 2, SIZE * 0.43)
RADIUS = SIZE * 0.30
# The mark, when the sweep reaches it as a share of the animation, and where it sits on the scope (degrees).
MARKS = (("bwm-logo.png", 0.18, 215), ("icon.png", 0.34, 0), ("vts-logo.png", 0.50, 145))
TITLE = "QUARTERMASTER"
SUBTITLE = "LITE  ·  WARDRIVE  ·  RECON  ·  SKY"


def ease_out(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def gold(alpha):
    return GOLD + (max(0, min(255, int(alpha))),)


BEAM_STEPS = 48
BEAM_FILLS = tuple(gold(150 * (1 - i / BEAM_STEPS) ** 1.6) for i in range(BEAM_STEPS))


def _beam(radius, sweep=0.0):
    """The beam at `sweep` degrees clockwise from pointing right, with its tail fading anticlockwise, as on a real
    scope. Drawn at its angle each frame: that is sharper than turning a picture of it, and on the CM5 about three
    times cheaper."""
    side = max(4, int(radius * 2) + 2)
    img = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, fill in enumerate(BEAM_FILLS):
        a0, a1 = sweep - i * 43.2 / BEAM_STEPS, sweep - (i + 1) * 43.2 / BEAM_STEPS
        d.pieslice((1, 1, side - 2, side - 2), a1, a0 + 0.5, fill=fill)
    return img


@lru_cache(maxsize=None)
def _glow(size):
    side = max(2, int(size * 1.6))
    img = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i in range(24, 0, -1):
        r = side / 2 * i / 24
        d.ellipse((side / 2 - r, side / 2 - r, side / 2 + r, side / 2 + r), fill=gold(40 * (1 - i / 24) ** 0.7))
    return img


@lru_cache(maxsize=None)
def _mark(name, side):
    path = ASSETS / name
    try:
        art = Image.open(path).convert("RGBA") if path.exists() else image(name)
    except Exception:
        return None
    if art is None:
        return None
    art = art.copy()
    art.thumbnail((side, side), Image.Resampling.LANCZOS)
    return art


def _rings(d, cx, cy, r, k):
    for ring in (0.33, 0.66, 1.0):
        rr = r * ring
        d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), outline=gold(40), width=max(1, round(1.5 * k)))
    d.line((cx - r, cy, cx + r, cy), fill=gold(40), width=max(1, round(1.5 * k)))
    d.line((cx, cy - r, cx, cy + r), fill=gold(40), width=max(1, round(1.5 * k)))


@lru_cache(maxsize=2)
def _scope(size):
    """The grown scope's rings and cross, drawn once."""
    k = size / SIZE
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    _rings(ImageDraw.Draw(img), CENTER[0] * k, CENTER[1] * k, RADIUS * k, k)
    return img


def _faded(art, share):
    """The picture with its alpha scaled by share (0 to 1), in steps of 1/32 so the results can be kept."""
    step = max(0, min(32, round(share * 32)))
    if step == 32:
        return art
    key = (id(art), step)
    out = _FADES.get(key)
    if out is None or out[0] is not art:
        if len(_FADES) > 256:
            _FADES.clear()
        faded = art.copy()
        faded.putalpha(art.getchannel("A").point([v * step // 32 for v in range(256)]))
        out = _FADES[key] = (art, faded)
    return out[1]


_FADES = {}  # (id of the picture, step) -> (the picture, kept alive so its id stays its own; the faded copy)


@lru_cache(maxsize=64)
def _words(text, face_name, face_size, fill, spacing, size):
    """A line of spaced capitals as a picture of its own, kept, so a frame pastes it instead of drawing each letter."""
    face = font(face_name, face_size)
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    widths = [probe.textlength(ch, font=face) for ch in text]
    total = int(sum(widths) + spacing * max(0, len(text) - 1)) + 4
    img = Image.new("RGBA", (max(1, total), face_size * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x = 2
    for ch, w in zip(text, widths):
        d.text((x, 0), ch, font=face, fill=fill)
        x += w + spacing
    return img


def frame(t, size=SIZE):
    """The picture at t, from 0 to 1."""
    k = size / SIZE
    cx, cy, radius = CENTER[0] * k, CENTER[1] * k, RADIUS * k
    img = Image.new("RGB", (size, size), BG)
    fade = 1.0 - ease_out((t - 0.9) / 0.1) if t > 0.9 else 1.0
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    grow = ease_out(t / 0.15)
    if grow >= 1:
        layer.paste(_scope(size))
    else:
        _rings(d, cx, cy, radius * grow, k)

    if t < 0.72 and grow > 0.05:
        sweep = (t * 540.0 - 90.0) % 360.0
        beam = _beam(radius * grow, sweep)
        layer.alpha_composite(beam, (int(cx - beam.width / 2), int(cy - beam.height / 2)))

    size_mark = radius * 0.46
    gather = ease_out((t - 0.62) / 0.18)
    for i, (name, at, angle) in enumerate(MARKS):
        if t < at:
            continue
        lock = ease_out((t - at) / 0.12)
        a = math.radians(angle - 90)
        sx, sy = cx + math.cos(a) * radius * 0.62, cy + math.sin(a) * radius * 0.62
        rx, ry = cx + (i - 1) * size_mark * 1.35, cy
        px, py = sx + (rx - sx) * gather, sy + (ry - sy) * gather
        ping = 1.0 - lock
        if ping > 0:
            pr = size_mark * (0.6 + lock * 0.6)
            d.ellipse((px - pr, py - pr, px + pr, py + pr), outline=gold(200 * ping), width=max(2, round(3 * k)))
        glow = _faded(_glow(int(size_mark)), lock)
        layer.alpha_composite(glow, (int(px - glow.width / 2), int(py - glow.height / 2)))
        art = _mark(name, int(size_mark))
        if art is not None:
            scale = 0.7 + 0.3 * lock
            if scale < 1:
                art = art.resize((max(1, int(art.width * scale)), max(1, int(art.height * scale))),
                                 Image.Resampling.BILINEAR)
            art = _faded(art, lock)
            layer.alpha_composite(art, (int(px - art.width / 2), int(py - art.height / 2)))

    if t > 0.55:
        shown = TITLE[:max(0, min(len(TITLE), int((t - 0.55) / 0.2 * len(TITLE))))]
        if shown:
            size_title = max(18, int(radius * 0.16))
            words = _words(shown, "bold", size_title, TEXT + (255,), size_title * 0.35, size)
            layer.alpha_composite(words, (int(cx - words.width / 2), int(cy + radius + 18 * k)))
        sub = ease_out((t - 0.72) / 0.15)
        if sub > 0:
            size_sub = max(10, int(radius * 0.065))
            line = _faded(_words(SUBTITLE, "ui", size_sub, GOLD + (255,), size_sub * 0.6, size), sub)
            layer.alpha_composite(line, (int(cx - line.width / 2), int(cy + radius + 26 * k + radius * 0.24)))
            version = _faded(_words("v%s  ·  Valleytech Solutions" % __version__, "ui", max(9, int(15 * k)),
                                    FAINT + (255,), 0, size), sub)
            layer.alpha_composite(version, (int(cx - version.width / 2), int(size - 52 * k)))

    if fade < 1:
        layer.putalpha(layer.getchannel("A").point([int(v * fade) for v in range(256)]))
    img.paste(layer, (0, 0), layer)
    return img


def warm():
    """Make the beam, the glow and the marks ahead of time, so that no frame waits for them."""
    _scope(SIZE)
    _glow(int(RADIUS * 0.46))
    for name, _, _ in MARKS:
        _mark(name, int(RADIUS * 0.46))
    size_title = max(18, int(RADIUS * 0.16))
    for n in range(1, len(TITLE) + 1):
        _words(TITLE[:n], "bold", size_title, TEXT + (255,), size_title * 0.35, SIZE)


class Intro:
    """Plays the radar from the moment the screen opens, while Quartermaster is still loading. The app takes over
    with stop(), which hands back when the animation began, so the Splash screen carries on without a jump."""

    def __init__(self, display):
        self.display = display
        self.started = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="intro")
        self._thread.start()

    def _run(self):
        try:
            self.display.show(frame(0.0))
            warm()
            self.started = time.monotonic()
            while not self._stop.is_set():
                at = time.monotonic()
                t = (at - self.started) / SECONDS
                self.display.show(frame(min(1.0, t)))
                if t >= 1.0:
                    self._stop.wait()
                    break
                self._stop.wait(max(0.0, FRAME - (time.monotonic() - at)))
        except Exception:
            pass

    def stop(self):
        self._stop.set()
        self._thread.join(5)
        return self.started
